#ifndef __SERVO_H
#define __SERVO_H

#include "stm32f10x.h"

/**
  * 函    数：初始化 SG90 舵机（TIM2_CH1 / PA0，固定 50Hz 20ms 周期，带安全上电与预装载）
  * 参    数：timer_hz TIM2 时钟频率（Hz）
  * 返 回 值：无
  */
/* @usage 独占 TIM2/PA0，50Hz；舵机电源应满足峰值电流，公共信号地。 */
void Servo_Init(uint32_t timer_hz);

/**
  * 函    数：设置舵机角度（0~180° 映射 500~2500us，仅写 CCR1 不复位定时器）
  */
void Servo_SetAngle(uint8_t angle);

/**
  * 函    数：直接设置舵机脉宽（500~2500us 限幅，仅写 CCR1）
  */
uint16_t Servo_SetPulseUs(uint16_t pulse_us);

/**
  * 函    数：安全启停舵机脉冲（0 时停通道并将 PA0 拉低，1 时恢复输出）
  */
void Servo_SetOutput(uint8_t enabled);

#endif
