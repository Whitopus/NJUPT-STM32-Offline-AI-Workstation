#ifndef __BUZZER_H
#define __BUZZER_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

/**
  * 函    数：将无遮挡引脚映射为 TIM2/TIM3 通道（PA0..3->TIM2 CH1..4, PA6/7/PB0/1->TIM3 CH1..4）
  * 返 回 值：1=合法（已写入 *out_tim_id 与 *out_ch），0=非法或 PB3~PB9 被 OLED 遮挡引脚
  */
uint8_t Buzzer_PinToTimCh(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_tim_id, uint8_t *out_ch);

/**
  * 函    数：在指定无遮挡 PWM 引脚上初始化无源蜂鸣器（常规首推 PA6/TIM3_CH1，示波器/电机题改 PA1/TIM2_CH2）
  */
/* @usage 无源蜂鸣器；TIM2/TIM3 时基分别独占，先核 PWM/舵机/采集。 */
uint8_t Buzzer_InitPin(GPIO_TypeDef *port, uint16_t pin, uint32_t timer_hz);

/**
  * 函    数：初始化无源蜂鸣器默认脚（PA6 / TIM3_CH1，避开被 OLED 遮挡的 PB6；与 Capture/Motor 互斥）
  */
void Buzzer_Init(uint32_t timer_hz);

/**
  * 函    数：初始化有源低电平触发蜂鸣器（如 GPIOB, GPIO_Pin_12）
  */
void Buzzer_InitActiveLow(GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：设置蜂鸣器频率与占空比（内置变化门控；有源模式下忽略 hz，仅 duty>0 鸣叫、duty==0 静音）
  * 注意事项：有源模式下无法输出 131~247Hz 音调，乐谱或音调题必须改用无源蜂鸣器接 PA6/PA1
  */
/* @usage 占空比 0..100%，duty=0 静音；有源模式忽略 hz，不能播音阶。 */
void Buzzer_SetTone(uint32_t hz, uint8_t duty);

/**
  * 函    数：查询当前蜂鸣器是否支持音调频率输出（1=无源 PWM 可变音调，0=有源低电平模式）
  */
uint8_t Buzzer_IsToneCapable(void);

/**
  * 函    数：非阻塞服务“1秒内两声短响”（0~199ms 响、200~399ms 停、400~599ms 响、600~999ms 停）
  */
void Buzzer_ServiceDoubleBeep(uint8_t active, uint16_t ms_in_sec, uint32_t hz);

/**
  * 函    数：非阻塞周期脉冲报警（如 1Hz/2Hz/4Hz 或距离报警，有源/无源通用）
  */
void Buzzer_ServicePulse(uint8_t active, uint32_t now_ms, uint16_t period_ms, uint16_t on_ms, uint32_t hz);

/**
  * 函    数：将音调编号 1~7 转换为低音频率（{131,147,165,175,196,220,247} Hz，越界返回 0）
  */
/* @usage 库内第三音为 165Hz；题面给频表时逐项照用题面。 */
uint16_t Buzzer_NoteToHz(uint8_t note_1_to_7);

/**
  * 函    数：将音调编号 1~7 转换为高音频率（{1047,1175,1319,1397,1568,1760,1976} Hz，贴合无源蜂鸣器高响度区）
  */
uint16_t Buzzer_NoteToHzHigh(uint8_t note_1_to_7);

/**
  * 函    数：触发一次非阻塞单次短鸣（到期由 Buzzer_Service(now) 自动静音；duration_ms==0 立即静音）
  */
/* @usage 只在触发边沿调一次，每轮由 Service 检查到期；多种鸣叫服务只选一个。 */
void Buzzer_Beep(uint32_t hz, uint16_t duration_ms, uint32_t now_ms);

/**
  * 函    数：主循环每轮调用一次，管理 Buzzer_Beep 到期自动静音（uint32_t 回绕安全）
  */
void Buzzer_Service(uint32_t now_ms);

/**
  * 函    数：查询单次短鸣是否进行中（1=鸣响中，0=空闲）
  */
uint8_t Buzzer_IsBeeping(void);

#endif
