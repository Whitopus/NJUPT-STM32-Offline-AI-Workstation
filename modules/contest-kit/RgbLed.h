#ifndef __RGBLED_H
#define __RGBLED_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

#define RGB_COLOR_OFF    0U
#define RGB_COLOR_RED    1U
#define RGB_COLOR_GREEN  2U
#define RGB_COLOR_YELLOW 3U
#define RGB_COLOR_BLUE   4U
#define RGB_COLOR_PURPLE 5U
#define RGB_COLOR_CYAN   6U
#define RGB_COLOR_WHITE  7U

/**
  * 函    数：初始化三色 LED（支持任意 3 路引脚，active_low=0 共阴高有效 / 1 共阳低有效）
  */
/* @usage 正赛共阳 4脚直插(COM=3.3V)，active_low=1U，低亮，三色各自独立串限流电阻；每轮硬色与软 PWM 选一种。 */
void RgbLed_Init(GPIO_TypeDef *r_port, uint16_t r_pin,
                 GPIO_TypeDef *g_port, uint16_t g_pin,
                 GPIO_TypeDef *b_port, uint16_t b_pin,
                 uint8_t active_low);

/**
  * 函    数：设置三色 LED 颜色（内置变化门控 + 独立通道置位/复位，零全灭毛刺）
  */
void RgbLed_SetColor(uint8_t color);

/**
  * 函    数：非阻塞任意频率闪烁报警（如 1Hz/2Hz/4Hz）
  */
/* @usage freq 需先换整 period_ms；now_ms 可传从报警开始的相对毫秒。 */
void RgbLed_ServiceBlink(uint8_t color, uint32_t now_ms, uint16_t period_ms, uint16_t on_ms);

/**
  * 函    数：纯计算七色平滑渐变占空比（phase 0..699: 红->黄->绿->青->蓝->紫->白->红，输出 0..100）
  */
void RgbLed_CalcRainbow(uint16_t phase_0_to_699, uint8_t *out_r, uint8_t *out_g, uint8_t *out_b);

#ifndef HOST_TEST
/**
  * 函    数：设置三色软件 PWM 占空比 (0..100%)，需在主循环配合 RgbLed_ServicePwm() 使用
  */
void RgbLed_SetDuty(uint8_t r_pct, uint8_t g_pct, uint8_t b_pct);

/**
  * 函    数：软 PWM 高频轮询服务（在主循环高频调用，刷新稳定性取决于最长阻塞）
  */
void RgbLed_ServicePwm(void);

/**
  * 函    数：全自动七色平滑渐变呼吸服务（period_ms 默认 4000，可选输出当前 R/G/B 占空比）
  */
void RgbLed_ServiceRainbow(uint32_t now_ms, uint16_t period_ms, uint8_t *out_r, uint8_t *out_g, uint8_t *out_b);
#endif

#endif
