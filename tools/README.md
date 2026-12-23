# Инструменты проверки ODT

Python 3, внешних зависимостей нет. Запуск из этой папки:

    cd tools
    python3 test_odt.py          # 27 базовых сценариев переписанного ODT-монитора
    python3 test_regressions.py  # PSW, навигация, ошибки ввода, LF, @ и layout ROM
    python3 test_opcodes.py      # независимые коды ветвлений и правила CMP
    python3 test_original.py     # исходный монитор: воспроизведение багов
    python3 test_layout.py       # исходный монитор с исправленным только layout ROM
    python3 test_vm2.py          # CPC/CPS, GO и правила H бита при RTI
    python3 test_bus.py          # host-тест bus FSM (требуется g++)

## Файлы

- `pdp11.py` — эмулятор процессора PDP-11 (набора команд достаточно для ODT) и модель консоли DL11.
- `disasm.py` — дизассемблер PDP-11, использовался для разбора листингов ROM.
- `odt_monitor.py` — мини-ассемблер PDP-11 и переписанный ODT-монитор;
  именно его генерация даёт образ ROM, вшитый в `../RetroShield.ino`.
- `test_odt.py` — базовые сценарии проверок переписанного монитора.
- `test_regressions.py` — assertions для PSW, переходов за R0/R7, `@` из PSW,
  недопустимых символов, подавления только первого LF, открытия адресов `2/` и `0/` из ячейки,
  записи и перепечатки `/` без цифр, границ RAM `13776`/`14000`, NXM-ответа `/?`,
  запрета записи в ROM и размера ROM.
- `test_opcodes.py` — независимые проверки octal-кодов `BVS=102400`,
  `BHIS/BCC=103000`, `BLO/BCS=103400`, работы флагов и `CMP = src - dst`.
- `odt_original.py` — точный порт оригинального `build_odt_rom()`/`init_memory()` на Python.
- `test_original.py`, `test_layout.py` — воспроизведение исходных багов
  (второй вариант — с исправленным только перекрытием секций ROM, чтобы отделить
  ошибки раскладки от ошибок логики).
- `test_vm2.py` — проверки `RCPC`/`RCPS`, `WCPC`/`WCPS`/`GO`, правила VM2 для H бита при `RTI` и halt-вход с печатью PC без баннера.
- `bus_host_test.cpp`, `test_bus.py`, `host/Arduino.h` — host-сборка настоящего `cpu_tick()`
  и регрессии адреса `0`, sampled `SYNC=0`, плавающей шины, чтения/записи, invalid/ROM, boot-слова,
  watchdog, восстановления шины после дампа и invalid-цикла, блокировки `AR` без адреса
  и команд `D`/`R`. Реализованные адресные обращения получают `RPLY`; несуществующая
  память и запись в ROM — нет, и попадают в дамп как `ERR`. ODT проверяет адрес до
  обращения и отвечает `?` для несуществующей ячейки. Дамп дополнительно содержит
  внутреннее состояние FSM (`LAT`, `DINact`, `DOUTact`, `BOOT`, `VALID`, `LSYNC`, `A`, `D`, `IDLE`).

Для отладочного стенда `CLCI` задан на 50 кГц: Timer1 prescaler 8, `OCR1A=39` при 16 МГц (период 20 мкс).
Эмулируемая RAM занимает 3072 слова (`0000000–013776`); ROM находится в `PROGMEM`.

Аварийный дамп выводится через USB-Serial Arduino на 115200 baud. `D`/`d`/`?` запрашивает
snapshot, `R`/`r` сбрасывает щит, очищает лог и перезапускает bus-таймер. Автоматический дамп
не останавливает тактовый таймер: шина продолжает работать.

Образ ROM в `RetroShield.ino` сгенерирован `odt_monitor.py` и дополнительно сверен
байт-в-байт с независимой C++-реализацией того же ассемблера.

## Источники проверок

- [DEC reference card](http://bitsavers.informatik.uni-stuttgart.de/pdf/westernPeripherals/Western-Peripherals_DC_230_TC_130_Reference_Card.pdf) — коды условных ветвлений PDP-11.
- [LSI-11 ODT/Console microcode](https://github.com/1801BM1/cpu11/blob/master/lsi/rom/doc/odt.md) — описание команд LSI-11 ODT из Processor Handbook: закрытие PSW, переходы за границы регистров и ответ `?` на недопустимые символы.
- [K1801VM2 emulator core](https://github.com/pdaxrom/k1801vm1/blob/master/core/core.c) — коды `START/WCPC/WCPS` и правило сохранения H при `RTI`.
- [Original RetroShield bus loop](https://github.com/jaquinn/RetroShield-KR1801VM2/blob/master/Arduino/KR1801VM2.ino) — фаза `CLCI` и захват адреса в адресной фазе.
