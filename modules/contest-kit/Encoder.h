#ifndef __ENCODER_H
#define __ENCODER_H

#include "stm32f10x.h"

/**
  * 函    数：初始化 360° 旋转编码器（两路内部上拉输入，16 态格雷码抗弹跳，不占定时器）
  * 参    数：port_a A 相端口
  * 参    数：pin_a A 相引脚
  * 参    数：port_b B 相端口
  * 参    数：pin_b B 相引脚
  * 返 回 值：无
  */
void Encoder_Init(GPIO_TypeDef *port_a, uint16_t pin_a,
                  GPIO_TypeDef *port_b, uint16_t pin_b);

/**
  * 函    数：设置每格（detent）对应的正交边沿数（常见 EC11 为 4 或 2，默认 4）
  */
void Encoder_SetStepsPerDetent(uint8_t steps);

/**
  * 函    数：重置编码器内部格雷码状态（测试或切页时使用）
  */
void Encoder_ResetState(uint8_t a, uint8_t b);

/**
  * 函    数：输入当前 A/B 电平，通过 16 态格雷码状态机返回完整一格增量（+1/-1/0）
  */
int8_t Encoder_Step(uint8_t a, uint8_t b);

/**
  * 函    数：轮询编码器引脚并返回增量（+1 / -1 / 0）
  */
int8_t Encoder_PollDelta(void);

/**
  * 函    数：将增量安全应用到受限数值范围（带上下限钳位）
  */
int32_t Encoder_ApplyDelta(int32_t cur, int8_t delta, int32_t step, int32_t min_v, int32_t max_v);

/**
  * 函    数：开启 A/B 相双边沿 EXTI 中断（防止 OLED 刷屏或超声波期间漏步）
  * 返 回 值：1=成功，0=未初始化、引脚非法、A/B 同 pin 号或 EXTI 已占
  */
/* @usage 两相 pin 号须不同，均须空闲 EXTI；返回 1 成功。开启后不再 Poll 累加。 */
uint8_t Encoder_EnableExti(void);

/**
  * 函    数：在 stm32f10x_it.c 的 EXTIx_IRQHandler 中调用，累积编码器增量
  */
void Encoder_OnExtiIrq(void);

/**
  * 函    数：原子读取并清零中断累计的编码器增量
  */
/* @usage 原子取出并清零有符号 int16_t；到 ApplyDelta 前勿直接窄化为 int8_t。 */
int16_t Encoder_TakeIrqDelta(void);

#endif
