#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SERIAL_8N1 0
#define F(x) x
#define PROGMEM
#define pgm_read_word(address) (*(const uint16_t *)(address))
extern uint8_t PINA,PINC,PORTA,PORTC,DDRA,DDRC,PORTL,PINL,DDRL,PORTB,PINB,DDRB,PORTG,PING,DDRG;
extern uint8_t TCCR1A,TCCR1B,TIMSK1;
extern uint16_t TCNT1,OCR1A;
#define WGM12 3
#define CS10 0
#define CS11 1
#define OCIE1A 1
#define TIMER1_COMPA_vect 0
#define ISR(v) void isr_##v()
#define noInterrupts()
#define interrupts()
void delayMicroseconds(unsigned int);
struct SerialClass {
  const char* input;
  int input_pos;
  SerialClass() : input(0), input_pos(0) {}
  void set_input(const char* s) { input = s; input_pos = 0; }
  void begin(unsigned long, int = 0);
  int available();
  int read();
  int availableForWrite();
  size_t write(uint8_t);
  void println(const char*);
};
extern SerialClass Serial, Serial1, Serial2, Serial3;
