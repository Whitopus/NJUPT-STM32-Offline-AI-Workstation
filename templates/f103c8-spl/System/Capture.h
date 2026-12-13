#ifndef CAPTURE_H
#define CAPTURE_H
#include "stm32f10x.h"
#define CAPTURE_TRACE_COLUMNS 121U

typedef enum { WAVE_UNKNOWN, WAVE_SQUARE, WAVE_SINE, WAVE_TRIANGLE } CaptureWave;
typedef struct {
    uint16_t min;
    uint16_t max;
    uint16_t mean;
    uint32_t frequency_tenths_hz;
    CaptureWave wave;
    uint16_t trace[CAPTURE_TRACE_COLUMNS];
} CaptureStats;
uint8_t Capture_Init(uint32_t timer_hz);
void Capture_Start(void);
void Capture_Stop(void);
/* 0 pending, 1 complete, 2 DMA error. Call Capture_Start before polling. */
uint8_t Capture_Poll(CaptureStats *stats);
#endif
