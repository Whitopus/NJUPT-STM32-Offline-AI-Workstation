#ifndef DUALCAP_H
#define DUALCAP_H
#include <stdint.h>

typedef struct {
    uint32_t a_hz_x10, b_hz_x10;
    uint32_t a_period_us, b_period_us;
    int32_t dt_us;
    int16_t P_x10;
    uint8_t a_lost, b_lost;
} DualCapResult;

typedef void (*DualCapHook)(void);
/* @usage TIM2 1 MHz, PA0=A PA1=B. Tick_Init first. Timeout must exceed longest period. */
uint8_t DualCap_Init(uint32_t timer_hz, uint32_t timeout_ms);
/* @usage Short ISR hook on every A rising edge, 0 detaches. Init clears hook. */
void DualCap_SetAHook(DualCapHook hook);
/* @usage 1 when both periods valid. B lag positive, (-T/2,T/2]. Compare phase only at equal frequencies. */
uint8_t DualCap_Read(DualCapResult *out);
int16_t DualCap_WrapPhase(int32_t angle_x10);
void DualCap_IRQHandler(void);
#endif
