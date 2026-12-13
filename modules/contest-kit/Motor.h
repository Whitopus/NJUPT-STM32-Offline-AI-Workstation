#ifndef __MOTOR_H
#define __MOTOR_H

#include "stm32f10x.h"

/**
  * 函    数：初始化 TB6612 直流电机驱动（2 路方向脚 + TIM3_CH1 / PA6 1kHz PWM）
  */
/* @usage 独占 TIM3/PA6；先配置真实方向脚、驱动使能、供电和共地。 */
void Motor_Init(uint32_t timer_hz, GPIO_TypeDef *in1_port, uint16_t in1_pin,
                GPIO_TypeDef *in2_port, uint16_t in2_pin);

/**
  * 函    数：设置电机速度（-100~+100，0 停止，换向先清 CCR1 防 H 桥冲击）
  */
void Motor_SetSpeed(int8_t speed);

/**
  * 函    数：短路刹车（IN1=1, IN2=1, CCR=0）
  */
void Motor_Brake(void);

/**
  * 函    数：自由滑行停止（IN1=0, IN2=0, CCR=0）
  */
void Motor_Coast(void);

#endif
