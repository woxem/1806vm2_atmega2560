#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "Arduino.h"

uint8_t PINA, PINC, PORTA, PORTC, DDRA, DDRC;
uint8_t PORTL, PINL, DDRL, PORTB, PINB, DDRB, PORTG, PING, DDRG;
uint8_t TCCR1A, TCCR1B, TIMSK1;
uint16_t TCNT1, OCR1A;
SerialClass Serial, Serial1, Serial2, Serial3;

void SerialClass::begin(unsigned long, int) {}
int SerialClass::available() { return 0; }
int SerialClass::read() { return -1; }
int SerialClass::availableForWrite() { return 0; }
size_t SerialClass::write(uint8_t) { return 1; }
void SerialClass::println(const char*) {}
void delayMicroseconds(unsigned int) {}

#include "../RetroShield.ino"

#define CHECK(c) do { if (!(c)) { \
  printf("bus host check failed at line %d: %s\n", __LINE__, #c); \
  return 1; \
} } while (0)

static void set_ad(uint16_t value) {
  uint16_t inverted = (uint16_t)~value;
  PINA = inverted & 0xFF;
  PINC = inverted >> 8;
}

static void reset_bus_state(void) {
  addr_latched = false;
  din_active = false;
  dout_active = false;
  boot_active = false;
  address_valid = false;
  last_sync_n = true;
  uP_ADDR = 0;
  uP_DATA = 0;
  bus_log_idx = 0;
  idle_ticks = 0;
  hang_dumped = false;
  AR_N_HIGH();
  RPLY_N_HIGH();
  uP_IN();
  PINL = _SEL_N | _INIT_N | _WTBT_N;
  PING = _SYNC_N | _DIN_N | _DOUT_N;
}

static void address_phase(uint16_t address) {
  set_ad(address);
  PING = _DIN_N | _DOUT_N;
  cpu_tick();
}

int main(void) {
  init_memory();

  reset_bus_state();
  address_phase(0);
  CHECK(uP_ADDR == 0);
  CHECK(addr_latched);

  PING = _SYNC_N | _DIN_N | _DOUT_N;
  set_ad(0xFFFF);
  cpu_tick();
  CHECK(uP_ADDR == 0);
  address_phase(0);
  CHECK(uP_ADDR == 0);

  reset_bus_state();
  address_phase(0100);
  CHECK(uP_ADDR == 0100);
  PING = _DIN_N;
  set_ad(0102);
  cpu_tick();
  CHECK(RAM[0100 >> 1] == 0102);
  CHECK((PORTL & _RPLY_N) == 0);

  reset_bus_state();
  address_phase(0);
  PING = _DOUT_N;
  cpu_tick();
  CHECK(uP_DATA == 0165200);
  CHECK((PORTL & _RPLY_N) == 0);

  reset_bus_state();
  PING = _DOUT_N;
  set_ad(0123);
  cpu_tick();
  CHECK(!addr_latched);

  reset_bus_state();
  address_phase(0164000);
  PING = _DOUT_N;
  cpu_tick();
  CHECK((PORTL & _RPLY_N) != 0);
  CHECK(bus_log[(bus_log_idx - 1) & 15].type == 4);

  reset_bus_state();
  address_phase(ROM_START);
  PING = _DIN_N;
  set_ad(0123);
  cpu_tick();
  CHECK((PORTL & _RPLY_N) != 0);
  CHECK(bus_log[(bus_log_idx - 1) & 15].type == 4);

  reset_bus_state();
  PINL &= ~_SEL_N;
  PING = _SYNC_N | _DOUT_N;
  cpu_tick();
  CHECK(boot_active);
  CHECK(uP_DATA == ODT_ROM[0]);
  CHECK((PORTL & _RPLY_N) != 0);

  puts("bus host tests: OK");
  return 0;
}
