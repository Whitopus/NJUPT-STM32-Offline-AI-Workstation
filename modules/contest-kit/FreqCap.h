#ifndef __FREQ_CAP_H
#define __FREQ_CAP_H

/*
 * 警告：FreqCap 使用 TIM1_CH1 (PA8) PWM 输入捕获，与 PhaseSync 互斥。
 */

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"

/**
  * 函    数：初始化 TIM1_CH1 (PA8) PWM 输入捕获（默认 1MHz 计数，测 20Hz~50kHz，与 PhaseSync 互斥）
  * 返 回 值：1=成功，0=时钟参数非法
  */
uint8_t FreqCap_Init(uint32_t timer_hz);

/**
  * 函    数：自定义计数频率初始化 TIM1_CH1（如 tick_hz=10000U 可测 1Hz~500Hz 低频方波）
  */
/* @usage TIM1 16 位；周期 tick 须 <=65535。降计数频率可测更低频，分辨率随之降低。 */
uint8_t FreqCap_InitEx(uint32_t timer_hz, uint32_t tick_hz);

/**
  * 函    数：非阻塞读取最新捕获的频率 (0.1Hz) 与占空比 (千分比 0~1000)，自动丢弃首周期脏值
  * 返 回 值：1=有新捕获并已写入，0=暂无新捕获
  */
/* @usage 主循环需要持续读以重臂；只在返回 1 时消费新值，单位 0.1Hz 与千分比。 */
uint8_t FreqCap_Read(uint32_t *out_hz_x10, uint16_t *out_duty_permille);

/**
  * 函    数：带拔线超时归零的周期轮询（有新捕获返回 1；超过 timeout_ms 无信号自动清零输出并返回 0）
  */
/* @usage 0 不等于立刻拔线：等待保留旧值，首次超时转无效时才清零；输出先初始化。 */
uint8_t FreqCap_Poll(uint32_t now_ms, uint32_t timeout_ms, uint32_t *out_hz_x10, uint16_t *out_duty_permille);

/**
  * 函    数：获取最新捕获的高电平脉宽（us，无信号或超时返回 0）
  */
uint32_t FreqCap_GetHighUs(void);

/**
  * 函    数：获取最新捕获的信号周期（us，无信号或超时返回 0）
  */
uint32_t FreqCap_GetPeriodUs(void);
#endif

/**
  * 函    数：纯计算频率 (0.1Hz) 与占空比 (千分比 0~1000)，默认 1MHz 时基
  */
uint8_t FreqCap_Calc(uint16_t period_us, uint16_t high_us, uint32_t *out_hz_x10, uint16_t *out_duty_permille);

/**
  * 函    数：通用时基换算频率 (0.1Hz) 与占空比 (千分比 0~1000)，支持低频计数时基
  */
uint8_t FreqCap_CalcEx(uint32_t tick_hz, uint16_t period_ticks, uint16_t high_ticks, uint32_t *out_hz_x10, uint16_t *out_duty_permille);

#endif
