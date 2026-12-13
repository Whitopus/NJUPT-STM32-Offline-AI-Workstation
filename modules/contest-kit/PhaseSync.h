#ifndef PHASESYNC_H
#define PHASESYNC_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

/**
  * 函    数：纯数学计算跟随输出比较点序列（支持 1x/2x 倍频与 0/90/180 度移相）
  */
uint8_t PhaseSync_CalcSchedule(uint16_t period_us, uint8_t mult, uint16_t phase_deg,
                               uint8_t *out_start_high, uint16_t out_toggles[4], uint8_t *out_count);

#ifndef HOST_TEST
/* @usage PA8 数字上升沿做参考，PA11 输出；占 TIM1，和 FreqCap 互斥。 */
void PhaseSync_Init(void);
/* @usage 主循环按题意传 active；禁止在未获启动条件时置 1。阈值导致的相位偏差须实测。 */
void PhaseSync_Service(uint8_t active);

/**
  * 函    数：设置跟随倍频 (1 或 2) 与滞后相位角 (0 / 90 / 180 度)，覆盖 20~1200Hz
  */
/* @usage 参数为倍频 1/2 与滞后角 0/90/180°；输入有效性由业务层判断。 */
void PhaseSync_SetMode(uint8_t mult_1_or_2, uint16_t phase_deg_0_90_180);
/* @usage TIM1_CC 向量内部共用钩子，由 FreqCap 注册；应用勿覆盖。 */
void PhaseSync_SetCcHook(void (*hook)(void));
#endif

#endif
