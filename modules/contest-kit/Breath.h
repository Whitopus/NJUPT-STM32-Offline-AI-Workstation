#ifndef __BREATH_H
#define __BREATH_H

#include "stm32f10x.h"

/**
  * 函    数：初始化呼吸灯（TIM2_CH1 / PA0，固定 1kHz 时基，仅改 CCR 不复位计数器）
  * 参    数：timer_hz TIM2 时钟频率（Hz）
  * 参    数：period_ms 呼吸周期（ms，建议 >= 3000，传 0 默认 4000）
  * 返 回 值：无
  */
/* @usage 占 TIM2/PA0；period_ms 为一整个呼吸周期，和同 TIM2 的其他库互斥。 */
void Breath_Init(uint32_t timer_hz, uint32_t period_ms);

/**
  * 函    数：启动/重置呼吸起点时间
  * 参    数：now_ms 当前系统毫秒数
  * 返 回 值：无
  */
void Breath_Start(uint32_t now_ms);

/**
  * 函    数：非阻塞更新呼吸灯占空比（仅写 TIM_SetCompare1，不复位 TIM2）
  * 参    数：now_ms 当前系统毫秒数
  * 返 回 值：当前占空比（0~100）
  */
/* @usage 返回 0..100 当前占空比；0 是亮度为零，调用不表示失败。 */
uint8_t Breath_Service(uint32_t now_ms);

#endif
