#ifndef __PWM_OUT_H
#define __PWM_OUT_H

#ifdef HOST_TEST
#include <stdint.h>
typedef struct {
    void *tim;
    uint8_t ch;
    uint32_t timer_hz;
    uint32_t last_hz;
    uint16_t last_duty;
    uint16_t arr;
} PwmOut;
#else
#include "stm32f10x.h"

/*
 * 注意事项：同一个 TIM 上的所有通道共用频率，PwmOut_Set 改频率会影响同一定时器的其他通道。
 * 允许通道：
 *   TIM2: CH1=PA0, CH2=PA1, CH3=PA2, CH4=PA3
 *   TIM3: CH1=PA6, CH2=PA7, CH3=PB0, CH4=PB1 (与 Capture 互斥)
 *   TIM4: CH1=PB6, CH2=PB7 (本机 PB3~PB9 被 OLED 遮挡/占用，TIM4 禁止接外部信号，优先用 TIM2/TIM3)
 *   TIM1: 留给 PhaseSync，禁止使用
 */
typedef struct {
    TIM_TypeDef *tim;
    uint8_t ch;
    uint32_t timer_hz;
    uint32_t last_hz;
    uint16_t last_duty;
    uint16_t arr;
} PwmOut;

/**
  * 函    数：初始化通用可变频 PWM 通道（不调用 TIM_DeInit，上电先推挽低电平再切 AF_PP）
  * 返 回 值：1=成功，0=仅支持 TIM2/TIM3 的 CH1..4，其他返回 0
  */
uint8_t PwmOut_Init(PwmOut *p, TIM_TypeDef *tim, uint8_t ch, uint32_t timer_hz);

/**
  * 函    数：设置频率(Hz)与占空比(千分比 0~1000)，内置变化门控与无毛刺更新
  */
void PwmOut_Set(PwmOut *p, uint32_t hz, uint16_t duty_permille);

/**
  * 函    数：在线更新 PWM 参数（跨频相位与切换波形须实测）
  */
/* @usage 频率 Hz、占空比千分比；在跑时减少强制装载，跨频切换相位须实测。 */
void PwmOut_SetSmooth(PwmOut *p, uint32_t hz, uint16_t duty_permille);

/**
  * 函    数：按整数百分比 (0~100) 调用在线更新
  */
/* @usage 频率 Hz、占空比 0..100%；先检查有效频率，再按题面限定端点。 */
void PwmOut_SetPctSmooth(PwmOut *p, uint32_t hz, uint8_t duty_pct);

/**
  * 函    数：停止输出（占空比置 0）
  */
/* @usage 写 CCR=0，预装载下下次更新生效；定时器仍继续计数。 */
void PwmOut_Stop(PwmOut *p);

/**
  * 函    数：按整数百分比 (0~100) 设置频率与占空比（免除 *10 换算失误）
  */
/* @usage 频率 Hz、占空比 0..100%；频率为 0 时不会停，停用请调用 Stop。 */
void PwmOut_SetPct(PwmOut *p, uint32_t hz, uint8_t duty_pct);

/**
  * 函    数：查询当前 PWM 是否处于有效输出状态（1=输出中，0=已停止）
  */
uint8_t PwmOut_IsRunning(const PwmOut *p);
#endif

/**
  * 函    数：纯计算 PSC/ARR/CCR（可用于宿主机回归测试）
  * 返 回 值：1=成功，0=参数非法或超出 16 位分频范围
  */
uint8_t PwmOut_Calc(uint32_t timer_hz, uint32_t hz, uint16_t duty_permille,
                    uint16_t *psc, uint16_t *arr, uint16_t *ccr);

/**
  * 函    数：根据当前 PSC/ARR 计算实际输出频率（单位 0.01Hz，供 OLED 显示）
  */
uint32_t PwmOut_GetActualHzX100(const PwmOut *p);

#endif
