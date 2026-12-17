// VIMPAC reference sensor reader: samples ONE analog input and streams it to the Raspberry Pi over USB serial.
//
// For: Arduino Uno / Nano (ATmega328P, 16 MHz, 5 V). Other boards need the timer/ADC code ported.
// NOT yet compiled or run on real hardware: see docs/hardware-checklist.md ("Reference sensor").
//
// What it does
//   - Timer1 triggers an ADC conversion on A0 every 125 us (8 kHz).
//   - 8 conversions are summed into one sample, so the output rate is 1000 Hz. The sum is a crude low-pass
//     (boxcar) that removes most of what would otherwise fold back below 500 Hz. It does NOT replace the analog
//     RC filter described in docs/hs-reference-setup.md section 4.
//   - Each sample is sent as a 6-byte packet: 0xA5, seq (u16 LE), sum (u16 LE), XOR of the four bytes between.
//     The Pi derives time from `seq` / fs and counts gaps in `seq` as lost samples.
//
// Protocol (500000 baud, 8N1; exact on a 16 MHz AVR)
//   Pi -> Arduino  'S' start streaming, 'X' stop. 'S' while already streaming is ignored.
//   Arduino -> Pi  once per start: "VIMPAC-HS fs=1000 max=8184 vref=5.000 os=8\n", then packets.
//   (os = conversions averaged per sample; the Pi divides the known averaging response out of the spectrum)
//
// The ADC reference is AVCC (the 5 V pin). Its real voltage matters: measure it with a multimeter and put it in
// VREF_VOLTS below (a USB port is often 4.7-5.1 V). Errors here are errors in the reference reading.

#include <Arduino.h>

static const uint8_t  ADC_CHANNEL = 0;       // A0
static const uint8_t  OVERSAMPLE  = 8;       // conversions per output sample (8 kHz / 8 = 1 kHz)
static const uint16_t FS_HZ       = 1000;
static const float    VREF_VOLTS  = 5.000;   // measure the 5V pin and enter it here
static const uint16_t MAX_SUM     = 1023U * OVERSAMPLE;  // 8184
static const uint8_t  RING        = 32;      // samples buffered while the serial port is busy
static const uint8_t  SYNC        = 0xA5;

volatile uint16_t ringSeq[RING];
volatile uint16_t ringVal[RING];
volatile uint8_t  ringHead = 0;              // written by the ADC interrupt
volatile uint8_t  ringTail = 0;              // advanced by loop(), read by the ADC interrupt
volatile uint16_t nextSeq = 0;
volatile uint16_t sum = 0;
volatile uint8_t  count = 0;
bool              streaming = false;

ISR(TIMER1_COMPA_vect) {
  ADCSRA |= _BV(ADSC);                       // start one conversion
}

ISR(ADC_vect) {
  sum += ADC;
  if (++count == OVERSAMPLE) {
    uint8_t h = ringHead;
    ringSeq[h] = nextSeq++;                  // seq keeps counting even if the ring is full: the Pi sees the gap
    ringVal[h] = sum;
    uint8_t n = (h + 1) % RING;
    if (n != ringTail) ringHead = n;         // full: drop this sample
    sum = 0;
    count = 0;
  }
}

void startStreaming() {
  noInterrupts();
  ringHead = ringTail = 0;
  nextSeq = 0;
  sum = 0;
  count = 0;
  // ADC: AVCC reference, right-adjusted, channel A0; enable, interrupt, prescaler 32 (500 kHz, ~26 us per conversion)
  ADMUX  = _BV(REFS0) | (ADC_CHANNEL & 0x07);
  ADCSRA = _BV(ADEN) | _BV(ADIE) | _BV(ADPS2) | _BV(ADPS0);
  // Timer1 CTC, prescaler 8: 16 MHz / 8 / 250 = 8 kHz
  TCCR1A = 0;
  TCCR1B = _BV(WGM12) | _BV(CS11);
  OCR1A  = 249;
  TCNT1  = 0;
  TIMSK1 = _BV(OCIE1A);
  interrupts();
  Serial.print(F("VIMPAC-HS fs="));
  Serial.print(FS_HZ);
  Serial.print(F(" max="));
  Serial.print(MAX_SUM);
  Serial.print(F(" vref="));
  Serial.print(VREF_VOLTS, 3);
  Serial.print(F(" os="));
  Serial.println(OVERSAMPLE);
  streaming = true;
}

void stopStreaming() {
  TIMSK1 = 0;
  streaming = false;
}

void setup() {
  Serial.begin(500000);
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'S' && !streaming) startStreaming();
    if (c == 'X' && streaming) stopStreaming();
  }
  while (streaming && ringTail != ringHead) {
    uint16_t seq = ringSeq[ringTail];
    uint16_t val = ringVal[ringTail];
    ringTail = (ringTail + 1) % RING;
    uint8_t p[6] = {SYNC, (uint8_t)seq, (uint8_t)(seq >> 8), (uint8_t)val, (uint8_t)(val >> 8), 0};
    p[5] = p[1] ^ p[2] ^ p[3] ^ p[4];
    Serial.write(p, sizeof p);
  }
}
