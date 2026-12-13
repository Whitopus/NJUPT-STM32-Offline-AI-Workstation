#ifndef PULSEGEN_H
#define PULSEGEN_H
#include <stdint.h>
#define PULSEGEN_MAX 256U
/* @usage TIM3 CH1 PA6, DMA1 CH3. Set tick_hz to an exact divisor of timer_hz. */
uint8_t PulseGen_Init(uint32_t timer_hz, uint32_t tick_hz);
/* @usage <=20 kHz, period 2..65536 ticks, 1..999 permille, 1..256 pulses. While busy new requests return 0 without retuning. */
uint8_t PulseGen_Burst(uint32_t hz, uint16_t duty_pm, uint16_t count);
/* @usage From edge ISR: high for 1..65535 ticks, zero immediately stops even when busy. */
uint8_t PulseGen_OneShot(uint16_t high_ticks);
uint8_t PulseGen_Busy(void);
void PulseGen_Stop(void);
void PulseGen_DMA_IRQHandler(void);
#endif
