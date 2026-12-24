// ============================================================================
// Высокоскоростной эмулятор ОЗУ + консоль DEC DLV11 для шины МПИ (Q-Bus / PDP-11)
// Платформа: Raspberry Pi Pico / RP2040 (earlephilhower/arduino-pico)
// Рекомендуемые настройки сборки: CPU Speed = 133 MHz (или 200 MHz), Optimize = -O3
// Режим отладки: ППР (BIRQ4) и ТПР (BIAKI) программно отключены (опрос флагов)
// ============================================================================

#pragma GCC optimize("O3")

#include <Arduino.h>
#include "hardware/pio.h"
#include "hardware/gpio.h"
#include "hardware/structs/sio.h"
#include "hardware/structs/padsbank0.h"
#include "hardware/irq.h"
#include "odt_rom.h"

// ============================================================================
// 1. КОНФИГУРАЦИЯ БАНКОВ ОЗУ (по 4К слов / 8 КБ на банк)
// ============================================================================
#define RAM_BANK_0 1 // 000000..017777_8 (0x0000..0x1FFF)
#define RAM_BANK_1 1 // 020000..037777_8 (0x2000..0x3FFF)
#define RAM_BANK_2 0 // 040000..057777_8 (0x4000..0x5FFF)
#define RAM_BANK_3 0 // 060000..077777_8 (0x6000..0x7FFF)
#define RAM_BANK_4 0 // 100000..117777_8 (0x8000..0x9FFF)
#define RAM_BANK_5 0 // 120000..137777_8 (0xA000..0xBFFF)
#define RAM_BANK_6 0 // 140000..157777_8 (0xC000..0xDFFF)
#define RAM_BANK_7 0 // 160000..177777_8 (0xE000..0xFFFF)

// ============================================================================
// 2. ПОЛНАЯ НАСТРОЙКА ВСЕХ ТАЙМИНГОВ, ЗАДЕРЖЕК И ФИЛЬТРОВ В ШАПКЕ (в тактах CPU)
//    1 такт CPU: 7.5 нс @ 133 МГц | 5.0 нс @ 200 МГц | 4.0 нс @ 250 МГц
// ============================================================================

// --- Входной тракт и захват адреса (СИА / PIO0 SM0) ---
#define PIO_SIA_GLITCH_FILTER          1     // 0 — мгновенный захват адреса по спаду СИА; 1 — перепроверка через 1 такт
#define PIO_CLKDIV                     1.0f  // Делитель частоты PIO (1.0f = полная частота CPU)
#define FAST_INPUT_SYNC_BYPASS         1     // 1 — отключить 2-тактовый синхронизатор на AD00..15, ВВОД, ВЫВОД, БТ
#define AD_BUS_PULLUPS                 1     // 1 — включить внутренние подтяжки pull-up на AD00..15 (ускоряет 0->1)

// --- Фаза чтения (ВВОД / BDIN) ---
#define VVOD_GLITCH_FILTER_PASSES      0     // Кол-во доп. проверок удержания ВВОД == 0 перед выдачей данных (0 = отключено)
#define DELAY_VVOD_BEFORE_DATA_NOPS    0     // Пауза (тактов) после детекта ВВОД перед включением выходов AD00..15
#define DELAY_VVOD_DATA_TO_SIP_NOPS    0     // Пауза (тактов) между выставлением данных AD00..15 и опусканием СИП
#define DELAY_VVOD_HOLD_SIP_NOPS       0     // Пауза (тактов) удержания СИП после возврата ВВОД в 1
#define DELAY_VVOD_SIP_TO_Z_NOPS       0     // Пауза (тактов) между снятием СИП и переводом AD00..15 обратно в Z

// --- Фаза записи (ВЫВОД / BDOUT) и БТ (BWTBT) ---
#define VYVOD_GLITCH_FILTER_PASSES     0     // Кол-во доп. проверок удержания ВЫВОД == 0 (0 = отключено)
#define DELAY_VYVOD_BEFORE_SAMPLE_NOPS 0     // Пауза (тактов) после детекта ВЫВОД перед чтением данных и БТ
#define BT_DOUBLE_CHECK_NOPS           2     // Пауза (тактов) между двумя чтениями БТ для фильтрации наводок (0 = 1 чтение)
#define DELAY_VYVOD_BEFORE_SIP_NOPS    0     // Пауза (тактов) после записи слова в ОЗУ перед выдачей СИП
#define DELAY_VYVOD_HOLD_SIP_NOPS      0     // Пауза (тактов) удержания СИП после возврата ВЫВОД в 1

// --- Электрические параметры выхода СИП (BRPLY) ---
#define SIP_DRIVE_STRENGTH             GPIO_DRIVE_STRENGTH_8MA
#define SIP_SLEW_RATE                  GPIO_SLEW_RATE_SLOW

// ============================================================================
// 3. НАСТРОЙКИ КОНСОЛИ DEC DLV11 И ПРОТОКОЛА ШИНЫ МПИ
// ============================================================================
#define DLV11_ENABLED                  1     // 1 — включить эмуляцию консоли DLV11 (177560..177566_8)
#define DLV11_IRQ_ENABLED              0     // 0 — ППР/ТПР программно отключены (не распаяны, работа по опросу)
#define DLV11_BASE_ADDR                0177560u
#define DLV11_RX_VECTOR                060u  // Вектор прерывания приёмника (060_8)
#define DLV11_TX_VECTOR                064u  // Вектор прерывания передатчика (064_8)

#define DLV11_USE_HW_UART0             1     // 1 — использовать аппаратный UART0 (GPIO 0 / GPIO 1)
#define DLV11_UART0_BAUD               115200
#define DLV11_MIRROR_USB_SERIAL        0     // 0 — отключить USB Serial для исключения задержек 1 мс (1 — включить)

#define DLV11_RING_SIZE                256u  // Размер кольцевых буферов RX/TX (строго степень 2!)
#define DLV11_RING_MASK                (DLV11_RING_SIZE - 1u)

#define USE_BBS7_QUAL                  0     // 1 — учитывать БС7 (GPIO 28) для разделения ОЗУ и страницы ВУ
#define HANDLE_SBR_RESET               0     // 1 — обрабатывать аппаратный сигнал СБРОС (BINIT, GPIO 27)
#define SWAP_RAM_BYTES                 0     // 0 — стандартный little-endian (чётный адрес = D00..07)

// ============================================================================
// 4. РАСПИНОВКА И ПОЛЯРНОСТЬ СИГНАЛОВ (0 = активный LOW, 1 = активный HIGH)
// ============================================================================
#define PIN_UART0_TX  0  // UART0 TX
#define PIN_UART0_RX  1  // UART0 RX

#define PIN_AD_BASE   2  // AD00..AD15 -> GPIO 2..17 (16 подряд идущих пинов, прямая шина)
#define PIN_SIA       19 // СИА   (BSYNC)
#define PIN_VVOD      20 // ВВОД  (BDIN)
#define PIN_VYVOD     21 // ВЫВОД (BDOUT)
#define PIN_SIP       22 // СИП   (BRPLY) — жёсткий выход push-pull
#define PIN_PPR       29 // ППР   (BIRQ4) — при DLV11_IRQ_ENABLED=0 переводится в Z (вход)
#define PIN_TPR       23 // ТПР   (BIAKI) — при DLV11_IRQ_ENABLED=0 не используется
#define PIN_BT        26 // БТ    (BWTBT)
#define PIN_SBR       27 // СБРОС (BINIT)
#define PIN_BBS7      28 // БС7   (BBS7)

#define INVERT_SIA    0
#define INVERT_VVOD   0
#define INVERT_VYVOD  0
#define INVERT_SIP    0
#define INVERT_PPR    0
#define INVERT_TPR    0
#define INVERT_BT     0

#define AD_BUS_MASK   (0xFFFFu << PIN_AD_BASE)
#define MASK_SIA      (1u << PIN_SIA)
#define MASK_VVOD     (1u << PIN_VVOD)
#define MASK_VYVOD    (1u << PIN_VYVOD)
#define MASK_SIP      (1u << PIN_SIP)
#define MASK_PPR      (1u << PIN_PPR)
#define MASK_TPR      (1u << PIN_TPR)
#define MASK_BT       (1u << PIN_BT)
#define MASK_SBR      (1u << PIN_SBR)
#define MASK_BBS7     (1u << PIN_BBS7)

#define SIA_ACTIVE    (INVERT_SIA   ? MASK_SIA   : 0u)
#define VVOD_ACTIVE   (INVERT_VVOD  ? MASK_VVOD  : 0u)
#define VYVOD_ACTIVE  (INVERT_VYVOD ? MASK_VYVOD : 0u)
#define TPR_ACTIVE    (INVERT_TPR   ? MASK_TPR   : 0u)
#define BT_ACTIVE     (INVERT_BT    ? MASK_BT    : 0u)

// ============================================================================
// 5. МАКРОСЫ РАЗВЁРТЫВАЕМЫХ ЗАДЕРЖЕК
// ============================================================================
#define DELAY_NOPS(count) do { \
    for (uint32_t _i = 0; _i < (uint32_t)(count); ++_i) { \
        __asm volatile("nop"); \
    } \
} while (0)

// ============================================================================
// 6. ПАМЯТЬ ОЗУ И ТАБЛИЦА ДЕШИФРАЦИИ СТРАНИЦ В SRAM4 (__scratch_x)
// ============================================================================
uint16_t __attribute__((aligned(4))) ram_raw[32768];

uint8_t __scratch_x("qbus_lut") valid_page_lut[16] = {
    (RAM_BANK_0 ? 1u : 0u), (RAM_BANK_0 ? 1u : 0u),
    (RAM_BANK_1 ? 1u : 0u), (RAM_BANK_1 ? 1u : 0u),
    (RAM_BANK_2 ? 1u : 0u), (RAM_BANK_2 ? 1u : 0u),
    (RAM_BANK_3 ? 1u : 0u), (RAM_BANK_3 ? 1u : 0u),
    (RAM_BANK_4 ? 1u : 0u), (RAM_BANK_4 ? 1u : 0u),
    (RAM_BANK_5 ? 1u : 0u), (RAM_BANK_5 ? 1u : 0u),
    (RAM_BANK_6 ? 1u : 0u), (RAM_BANK_6 ? 1u : 0u),
    (RAM_BANK_7 ? 1u : 0u), (RAM_BANK_7 ? 1u : 0u),
};

// ============================================================================
// 7. LOCK-FREE SPSC КОЛЬЦЕВЫЕ БУФЕРЫ CORE0 <-> CORE1 (БЕЗ ГОНКИ ФЛАГОВ)
// ============================================================================
// Канал RX (Терминал Core0 -> DLV11 RBUF Core1):
volatile uint8_t  dlv_rx_ring[DLV11_RING_SIZE];
volatile uint32_t dlv_rx_head = 0; // Пишет только Core0
volatile uint32_t dlv_rx_tail = 0; // Пишет только Core1

// Канал TX (DLV11 XBUF Core1 -> Терминал Core0):
volatile uint8_t  dlv_tx_ring[DLV11_RING_SIZE];
volatile uint32_t dlv_tx_head = 0; // Пишет только Core1
volatile uint32_t dlv_tx_tail = 0; // Пишет только Core0

// Состояние регистров DLV11 на Core1 (размещено в SRAM4 для нулевой задержки)
uint8_t __scratch_x("dlv_state") dlv_rcsr_ie    = 0; // Бит 6 RCSR (хранение бита IE)
uint8_t __scratch_x("dlv_state") dlv_xcsr_ie    = 0; // Бит 6 XCSR (хранение бита IE)
uint8_t __scratch_x("dlv_state") dlv_rx_done    = 0; // Бит 7 RCSR (готовность приёмника)
uint8_t __scratch_x("dlv_state") dlv_rx_latched = 0; // Защёлкнутый символ для RBUF

// ============================================================================
// 8. ПРОГРАММА PIO0 SM0 ДЛЯ АППАРАТНОГО ЗАХВАТА АДРЕСА ПО СПАДУ СИА
// ============================================================================
#if PIO_SIA_GLITCH_FILTER
static const uint16_t qbus_pio_instructions[] = {
    // 0: wait_sia_high:
    0x00c2, // jmp pin, 2         ; Если СИА == 1 -> переходим к выборке адреса
    0x0000, // jmp 0              ; Ждём окончания предыдущего цикла (СИА == 1)
    // 2: loop_sample:
    0xa0c0, // mov isr, pins      ; Непрерывно защёлкиваем AD00..15 в ISR пока СИА == 1
    0x00c2, // jmp pin, 2         ; Пока СИА == 1, продолжаем обновлять ISR
    // 4: glitch_filter (СИА упал в 0, перепроверяем через 1 такт БЕЗ перезаписи ISR):
    0x00c2, // jmp pin, 2         ; Если была игла и СИА вернулся в 1 -> назад на выборку
    // 5: push_addr:
    0x8000, // push noblock       ; Отправляем сохранённый в ISR адрес в RX FIFO
    0x0000, // jmp 0              ; Ждём возврата СИА в 1
};
#define QBUS_PIO_LEN 7
#else
static const uint16_t qbus_pio_instructions[] = {
// 0: wait_sia_high:
0x00c2, // jmp pin, 2         ; Если СИА == 1 -> переходим к выборке адреса
0x0000, // jmp 0              ; Ждём окончания предыдущего цикла (СИА == 1)
// 2: loop_sample:
0xa0c0, // mov isr, pins      ; Непрерывно защёлкиваем AD00..15 в ISR пока СИА == 1
0x00c2, // jmp pin, 2         ; Как только СИА == 0 -> сразу фиксируем ISR
// 4: push_addr:
0x8000, // push noblock       ; Отправляем сохранённый в ISR адрес в RX FIFO
0x0000, // jmp 0              ; Ждём возврата СИА в 1
};
#define QBUS_PIO_LEN 6
#endif
static const struct pio_program qbus_pio_program = {
.instructions = qbus_pio_instructions,
.length = QBUS_PIO_LEN,
.origin = -1,
.pio_version = 0,
};
// ============================================================================
// 9. ИНИЦИАЛИЗАЦИЯ GPIO И PIO0 SM0
// ============================================================================
static void init_bus_hardware() {
// Шина AD00..AD15: входы (Z-состояние)
for (uint pin = PIN_AD_BASE; pin < PIN_AD_BASE + 16; ++pin) {
gpio_init(pin);
gpio_set_dir(pin, GPIO_IN);
#if AD_BUS_PULLUPS
gpio_pull_up(pin);
#else
gpio_disable_pulls(pin);
#endif
gpio_set_slew_rate(pin, GPIO_SLEW_RATE_FAST);
gpio_set_drive_strength(pin, GPIO_DRIVE_STRENGTH_8MA);
hw_set_bits(&pads_bank0_hw->io[pin], PADS_BANK0_GPIO0_IE_BITS);
}
// Управляющие входы: СИА, ВВОД, ВЫВОД, ТПР, БТ, СБРОС, БС7
const uint in_pins[] = {PIN_SIA, PIN_VVOD, PIN_VYVOD, PIN_TPR, PIN_BT, PIN_SBR, PIN_BBS7};
for (uint pin : in_pins) {
gpio_init(pin);
gpio_set_dir(pin, GPIO_IN);
gpio_pull_up(pin);
}
#if FAST_INPUT_SYNC_BYPASS
pio0->input_sync_bypass |= (AD_BUS_MASK | MASK_VVOD | MASK_VYVOD | MASK_BT);
#endif
// Выход СИП (BRPLY): жёсткий push-pull, исходно в неактивном уровне
gpio_init(PIN_SIP);
gpio_put(PIN_SIP, INVERT_SIP ? 0 : 1);
gpio_set_dir(PIN_SIP, GPIO_OUT);
gpio_set_slew_rate(PIN_SIP, SIP_SLEW_RATE);
gpio_set_drive_strength(PIN_SIP, SIP_DRIVE_STRENGTH);
// Линия ППР (BIRQ4): при DLV11_IRQ_ENABLED == 0 держим в Z (вход с подтяжкой)
gpio_init(PIN_PPR);
#if DLV11_IRQ_ENABLED
gpio_put(PIN_PPR, INVERT_PPR ? 0 : 1);
gpio_set_dir(PIN_PPR, GPIO_OUT);
gpio_set_slew_rate(PIN_PPR, GPIO_SLEW_RATE_SLOW);
gpio_set_drive_strength(PIN_PPR, GPIO_DRIVE_STRENGTH_8MA);
#else
gpio_set_dir(PIN_PPR, GPIO_IN);
gpio_pull_up(PIN_PPR);
#endif
// Настройка PIO0 SM0
uint offset = pio_add_program(pio0, &qbus_pio_program);
pio_sm_config c = pio_get_default_sm_config();
sm_config_set_wrap(&c, offset, offset + qbus_pio_program.length - 1);
sm_config_set_in_pins(&c, PIN_AD_BASE);
sm_config_set_jmp_pin(&c, PIN_SIA);
sm_config_set_in_shift(&c, false, false, 16);
sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_RX);
sm_config_set_clkdiv(&c, PIO_CLKDIV);
pio_sm_init(pio0, 0, offset, &c);
pio_sm_clear_fifos(pio0, 0);
pio_sm_set_enabled(pio0, 0, true);
}
// ============================================================================
// 10. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ DLV11 В SRAM4 (__scratch_x)
// ============================================================================
static __force_inline void dlv11_pull_rx_from_ring() {
#if DLV11_ENABLED
if (!dlv_rx_done) {
const uint32_t tail = dlv_rx_tail;
if (tail != dlv_rx_head) {
__dmb();
dlv_rx_latched = dlv_rx_ring[tail & DLV11_RING_MASK];
__dmb();
dlv_rx_tail = tail + 1u;
dlv_rx_done = 1u;
}
}
#endif
}
static __force_inline uint8_t dlv11_is_tx_ready() {
#if DLV11_ENABLED
const uint32_t next_head = dlv_tx_head + 1u;
return ((next_head - dlv_tx_tail) <= DLV11_RING_SIZE) ? 1u : 0u;
#else
return 1u;
#endif
}
// Обслуживание транзакции обращения к регистрам DLV11 (177560..177566_8)
static void __scratch_x("qbus_dlv11") dlv11_handle_bus_cycle(sio_hw_t *const sio, const uint32_t addr) {
#if DLV11_ENABLED
const uint32_t reg_offset = addr & 07u; // 0=RCSR, 2=RBUF, 4=XCSR, 6=XBUF
// Подтягиваем очередной символ из RX-кольца перед проверкой регистров
dlv11_pull_rx_from_ring();
while (true) {
const uint32_t pins = sio->gpio_in;
// 1. Чтение регистра DLV11 (ВВОД)
if ((pins & MASK_VVOD) == VVOD_ACTIVE) {
uint16_t val = 0;
if (reg_offset == 0u) {
// 177560: RCSR (бит 7 = DONE, бит 6 = IE)
val = (dlv_rx_done ? 0x0080u : 0u) | (dlv_rcsr_ie ? 0x0040u : 0u);
} else if (reg_offset == 2u) {
// 177562: RBUF (чтение сбрасывает DONE и сразу подтягивает следующий байт)
val = dlv_rx_latched;
dlv_rx_done = 0u;
dlv11_pull_rx_from_ring();
} else if (reg_offset == 4u) {
// 177564: XCSR (бит 7 = RDY, бит 6 = IE)
val = (dlv11_is_tx_ready() ? 0x0080u : 0u) | (dlv_xcsr_ie ? 0x0040u : 0u);
} else if (reg_offset == 6u) {
// 177566: XBUF (при чтении возвращает 0)
val = 0;
}
const uint32_t data_bits = (static_cast<uint32_t>(val) << PIN_AD_BASE);
#if INVERT_SIP
sio->gpio_out    = data_bits;
sio->gpio_oe_set = AD_BUS_MASK;
DELAY_NOPS(DELAY_VVOD_DATA_TO_SIP_NOPS);
sio->gpio_set    = MASK_SIP;
#else
sio->gpio_out    = data_bits | MASK_SIP;
sio->gpio_oe_set = AD_BUS_MASK;
DELAY_NOPS(DELAY_VVOD_DATA_TO_SIP_NOPS);
sio->gpio_clr    = MASK_SIP;
#endif
while ((sio->gpio_in & MASK_VVOD) == VVOD_ACTIVE) {
tight_loop_contents();
}
DELAY_NOPS(DELAY_VVOD_HOLD_SIP_NOPS);
#if INVERT_SIP
sio->gpio_clr    = MASK_SIP;
#else
sio->gpio_set    = MASK_SIP;
#endif
DELAY_NOPS(DELAY_VVOD_SIP_TO_Z_NOPS);
sio->gpio_oe_clr = AD_BUS_MASK;
}
// 2. Запись в регистр DLV11 (ВЫВОД)
else if ((pins & MASK_VYVOD) == VYVOD_ACTIVE) {
DELAY_NOPS(DELAY_VYVOD_BEFORE_SAMPLE_NOPS);
const uint32_t bus_sample = sio->gpio_in;
const uint16_t data_in = static_cast<uint16_t>((bus_sample & AD_BUS_MASK) >> PIN_AD_BASE);
// Игнорируем запись в старший нечётный байт регистра (A0 == 1)
if ((addr & 1u) == 0u) {
if (reg_offset == 0u) {
// 177560: RCSR — запись бита 6 (IE)
dlv_rcsr_ie = (data_in & 0x0040u) ? 1u : 0u;
} else if (reg_offset == 4u) {
// 177564: XCSR — запись бита 6 (IE)
dlv_xcsr_ie = (data_in & 0x0040u) ? 1u : 0u;
} else if (reg_offset == 6u) {
// 177566: XBUF — кладём символ в lock-free TX-кольцо для Core0
const uint32_t head = dlv_tx_head;
if (((head + 1u) - dlv_tx_tail) <= DLV11_RING_SIZE) {
dlv_tx_ring[head & DLV11_RING_MASK] = static_cast<uint8_t>(data_in & 0xFFu);
__dmb();
dlv_tx_head = head + 1u;
}
}
}
DELAY_NOPS(DELAY_VYVOD_BEFORE_SIP_NOPS);
#if INVERT_SIP
sio->gpio_set = MASK_SIP;
#else
sio->gpio_clr = MASK_SIP;
#endif
while ((sio->gpio_in & MASK_VYVOD) == VYVOD_ACTIVE) {
tight_loop_contents();
}
DELAY_NOPS(DELAY_VYVOD_HOLD_SIP_NOPS);
#if INVERT_SIP
sio->gpio_clr = MASK_SIP;
#else
sio->gpio_set = MASK_SIP;
#endif
}
// 3. Конец транзакции (СИА неактивен)
else if ((pins & MASK_SIA) != SIA_ACTIVE) {
break;
}
}
#else
(void)sio;
(void)addr;
#endif
}
static void init_odt_memory() {
ram_raw[0000000 >> 1] = ODT_MAIN_START;
ram_raw[0000002 >> 1] = 0000600;
ram_raw[0000004 >> 1] = ODT_MAIN_START;
ram_raw[0000006 >> 1] = 0000600;
ram_raw[0000010 >> 1] = ODT_MAIN_START;
ram_raw[0000012 >> 1] = 0000600;
ram_raw[0000170 >> 1] = ODT_HALT_ENTRY;
ram_raw[0000172 >> 1] = 0000600;
ram_raw[0001000 >> 1] = 0105737;
ram_raw[0001002 >> 1] = 0177564;
ram_raw[0001004 >> 1] = 0100375;
ram_raw[0001006 >> 1] = 0112737;
ram_raw[0001010 >> 1] = 0000041;
ram_raw[0001012 >> 1] = 0177566;
ram_raw[0001014 >> 1] = 0000000;
}

// ============================================================================
// 11. ОСНОВНОЙ ЦИКЛ ОБСЛУЖИВАНИЯ ШИНЫ НА CORE1 (SRAM4 / __scratch_x)
// ============================================================================
void __scratch_x("qbus_core1") core1_bus_loop() {
irq_set_mask_enabled(0xFFFFFFFFu, false);
io_ro_32 *const pio_fstat = &pio0->fstat;
io_ro_32 *const pio_rxf0  = &pio0->rxf[0];
sio_hw_t *const sio       = sio_hw;
uint16_t *const ram       = ram_raw;
const uint8_t *const lut  = valid_page_lut;
const uint32_t rx_empty_bit = (1u << (PIO_FSTAT_RXEMPTY_LSB + 0));
const uint32_t ad_mask      = AD_BUS_MASK;
const uint32_t sip_mask     = MASK_SIP;
const uint32_t sia_mask     = MASK_SIA;
const uint32_t vvod_mask    = MASK_VVOD;
const uint32_t vyvod_mask   = MASK_VYVOD;
const uint32_t bt_mask      = MASK_BT;
// Исходное состояние выходов: AD00..15 в Z, СИП неактивен
sio->gpio_oe_clr = ad_mask;
#if INVERT_SIP
sio->gpio_clr    = sip_mask;
#else
sio->gpio_set    = sip_mask;
#endif
sio->gpio_oe_set = sip_mask;
while (true) {
// Ожидание захвата адреса в PIO RX FIFO
while (__builtin_expect((*pio_fstat & rx_empty_bit) != 0, 1)) {
tight_loop_contents();
}
// Вычитываем самый свежий адрес из RX FIFO (защита от рассинхронизации при помехах СИА)
uint32_t addr = (*pio_rxf0) & 0xFFFFu;
while (__builtin_expect((*pio_fstat & rx_empty_bit) == 0, 0)) {
addr = (*pio_rxf0) & 0xFFFFu;
}
// Если СИА уже успел вернуться в 1 (ложный всплеск / помеха), пропускаем фантомный адрес
if (__builtin_expect((sio->gpio_in & sia_mask) != SIA_ACTIVE, 0)) {
continue;
}
// 1. ПРИОРИТЕТНАЯ ДЕШИФРАЦИЯ ОЗУ И ODT ROM
const bool rom_cycle = (addr >= ODT_ROM_START && addr <= ODT_ROM_END);
if (__builtin_expect((lut[addr >> 12] != 0) || rom_cycle, 1)) {
#if USE_BBS7_QUAL
if ((sio->gpio_in & MASK_BBS7) == 0) {
continue;
}
#endif
uint16_t *const memory = rom_cycle ? odt_rom : ram;
const uint32_t word_idx = rom_cycle ? ((addr - ODT_ROM_START) >> 1) : (addr >> 1);
// Предзагрузка слова из памяти в gpio_out в паузе между СИА и ВВОД
#if INVERT_SIP
sio->gpio_out = (static_cast<uint32_t>(memory[word_idx]) << PIN_AD_BASE);
#else
sio->gpio_out = (static_cast<uint32_t>(memory[word_idx]) << PIN_AD_BASE) | sip_mask;
#endif
while (true) {
const uint32_t pins = sio->gpio_in;
// --- ВЕТКА ЧТЕНИЯ (ВВОД / BDIN) ---
if ((pins & vvod_mask) == VVOD_ACTIVE) {
#if VVOD_GLITCH_FILTER_PASSES > 0
bool valid_vvod = true;
for (uint32_t f = 0; f < VVOD_GLITCH_FILTER_PASSES; ++f) {
if ((sio->gpio_in & vvod_mask) != VVOD_ACTIVE) {
valid_vvod = false;
break;
}
}
if (!valid_vvod) continue;
#endif
DELAY_NOPS(DELAY_VVOD_BEFORE_DATA_NOPS);
sio->gpio_oe_set = ad_mask;
DELAY_NOPS(DELAY_VVOD_DATA_TO_SIP_NOPS);
#if INVERT_SIP
sio->gpio_set = sip_mask;
#else
sio->gpio_clr = sip_mask;
#endif
while ((sio->gpio_in & vvod_mask) == VVOD_ACTIVE) {
tight_loop_contents();
}
DELAY_NOPS(DELAY_VVOD_HOLD_SIP_NOPS);
#if INVERT_SIP
sio->gpio_clr = sip_mask;
#else
sio->gpio_set = sip_mask;
#endif
DELAY_NOPS(DELAY_VVOD_SIP_TO_Z_NOPS);
sio->gpio_oe_clr = ad_mask;
}
// --- ВЕТКА ЗАПИСИ (ВЫВОД / BDOUT) ---
else if ((pins & vyvod_mask) == VYVOD_ACTIVE) {
if (rom_cycle) {
break;
}
#if VYVOD_GLITCH_FILTER_PASSES > 0
bool valid_vyvod = true;
for (uint32_t f = 0; f < VYVOD_GLITCH_FILTER_PASSES; ++f) {
if ((sio->gpio_in & vyvod_mask) != VYVOD_ACTIVE) {
valid_vyvod = false;
break;
}
}
if (!valid_vyvod) continue;
#endif
DELAY_NOPS(DELAY_VYVOD_BEFORE_SAMPLE_NOPS);
const uint32_t bus_sample = sio->gpio_in;
const uint16_t data_in = static_cast<uint16_t>((bus_sample & ad_mask) >> PIN_AD_BASE);
bool is_byte_op = ((bus_sample & bt_mask) == BT_ACTIVE);
#if BT_DOUBLE_CHECK_NOPS > 0
if (is_byte_op) {
DELAY_NOPS(BT_DOUBLE_CHECK_NOPS);
is_byte_op = ((sio->gpio_in & bt_mask) == BT_ACTIVE);
}
#endif
if (is_byte_op) {
uint16_t cell = ram[word_idx];
#if SWAP_RAM_BYTES
if ((addr & 1u) == 0u) {
cell = (cell & 0x00FFu) | (data_in & 0xFF00u);
} else {
cell = (cell & 0xFF00u) | (data_in & 0x00FFu);
}
#else
if ((addr & 1u) == 0u) {
cell = (cell & 0xFF00u) | (data_in & 0x00FFu);
} else {
cell = (cell & 0x00FFu) | (data_in & 0xFF00u);
}
#endif
ram[word_idx] = cell;
} else {
ram[word_idx] = data_in;
}
DELAY_NOPS(DELAY_VYVOD_BEFORE_SIP_NOPS);
#if INVERT_SIP
sio->gpio_set = sip_mask;
#else
sio->gpio_clr = sip_mask;
#endif
while ((sio->gpio_in & vyvod_mask) == VYVOD_ACTIVE) {
tight_loop_contents();
}
DELAY_NOPS(DELAY_VYVOD_HOLD_SIP_NOPS);
#if INVERT_SIP
sio->gpio_clr = sip_mask;
#else
sio->gpio_set = sip_mask;
#endif
}
// --- КОНЕЦ ТРАНЗАКЦИИ (СИА НЕАКТИВЕН) ---
else if ((pins & sia_mask) != SIA_ACTIVE) {
break;
}
}
}
#if DLV11_ENABLED
// 2. ДЕШИФРАЦИЯ РЕГИСТРОВ КОНСОЛИ DEC DLV11 (177560..177566_8)
else if ((addr & 0177770u) == (DLV11_BASE_ADDR & 0177770u)) {
dlv11_handle_bus_cycle(sio, addr);
}
#endif
#if HANDLE_SBR_RESET
if (__builtin_expect((sio->gpio_in & MASK_SBR) == 0, 0)) {
for (uint32_t page = 0; page < 16; ++page) {
if (lut[page]) {
uint32_t *p = reinterpret_cast<uint32_t *>(&ram[page << 11]);
for (uint32_t i = 0; i < 1024; ++i) p[i] = 0;
}
}
init_odt_memory();
#if DLV11_ENABLED
dlv_rcsr_ie = 0;
dlv_xcsr_ie = 0;
dlv_rx_done = 0;
dlv_rx_tail = dlv_rx_head;
#endif
while ((sio->gpio_in & MASK_SBR) == 0) tight_loop_contents();
}
#endif
}
}
// ============================================================================
// 12. CORE0: ОБСЛУЖИВАНИЕ АППАРАТНОГО UART0 И USB SERIAL (БЕЗ ВМЕШАТЕЛЬСТВА В ШИНУ)
// ============================================================================
void setup() {
memset(ram_raw, 0, sizeof(ram_raw));
init_odt_memory();
#if DLV11_ENABLED && DLV11_USE_HW_UART0
Serial1.setTX(PIN_UART0_TX);
Serial1.setRX(PIN_UART0_RX);
Serial1.setFIFOSize(256);
Serial1.begin(DLV11_UART0_BAUD);
#endif
#if DLV11_ENABLED && DLV11_MIRROR_USB_SERIAL
Serial.begin(115200);
#endif
init_bus_hardware();
multicore_launch_core1(core1_bus_loop);
}
void loop() {
#if DLV11_ENABLED
// 1. ПРИОРИТЕТНЫЙ ПРИЁМ ИЗ ТЕРМИНАЛА В RX-КОЛЬЦО (чтобы UART FIFO не переполнялся)
uint32_t rx_head = dlv_rx_head;
#if DLV11_USE_HW_UART0
while (Serial1.available() > 0 && ((rx_head + 1u) - dlv_rx_tail) <= DLV11_RING_SIZE) {
const int c = Serial1.read();
if (c >= 0) {
dlv_rx_ring[rx_head & DLV11_RING_MASK] = static_cast<uint8_t>(c & 0xFF);
++rx_head;
}
}
#endif
#if DLV11_MIRROR_USB_SERIAL
if (Serial) {
while (Serial.available() > 0 && ((rx_head + 1u) - dlv_rx_tail) <= DLV11_RING_SIZE) {
const int c = Serial.read();
if (c >= 0) {
dlv_rx_ring[rx_head & DLV11_RING_MASK] = static_cast<uint8_t>(c & 0xFF);
++rx_head;
}
}
}
#endif
if (rx_head != dlv_rx_head) {
__dmb();
dlv_rx_head = rx_head;
}
// 2. ОТПРАВКА ДАННЫХ ИЗ TX-КОЛЬЦА В UART0 И USB SERIAL
uint32_t tx_tail = dlv_tx_tail;
const uint32_t tx_head = dlv_tx_head;
if (tx_tail != tx_head) {
__dmb();
#if DLV11_USE_HW_UART0
while (tx_tail != tx_head && Serial1.availableForWrite() > 0) {
const uint8_t ch = dlv_tx_ring[tx_tail & DLV11_RING_MASK];
Serial1.write(ch);
++tx_tail;
}
#else
tx_tail = tx_head;
#endif
#if DLV11_MIRROR_USB_SERIAL
if (Serial && Serial.availableForWrite() > 0) {
uint8_t burst[64];
size_t count = 0;
uint32_t scan = dlv_tx_tail;
while (scan != tx_tail && count < sizeof(burst)) {
burst[count++] = dlv_tx_ring[scan & DLV11_RING_MASK];
++scan;
}
if (count > 0) {
Serial.write(burst, count);
}
}
#endif
__dmb();
dlv_tx_tail = tx_tail;
}
#else
__wfi();
#endif
}