#ifndef __KEY_H
#define __KEY_H

#ifdef HOST_TEST
#include <stdint.h>
#ifndef KEY_HOST_GPIO_TYPEDEF
#define KEY_HOST_GPIO_TYPEDEF
typedef int GPIO_TypeDef;
#endif
#else
#include "stm32f10x.h"
#endif

/* 注意：每路 ch (0~5) 每轮主循环仅可调用一种 Key_Poll* 一次，严禁同一 ch 在 main() 与任务中重复轮询或混用 */

#define KEY_MAX_CHANNELS 6U

#define KEY_EVT_NONE  0U
#define KEY_EVT_SHORT 1U
#define KEY_EVT_LONG  2U

/**
  * 函    数：初始化一路上拉输入按键（带物理上电按住防误触保护）
  * 参    数：ch 通道编号 0~5
  * 参    数：port GPIO 端口（如 GPIOA、GPIOB）
  * 参    数：pin GPIO 引脚（如 GPIO_Pin_7）
  * 返 回 值：无
  */
void Key_InitChannel(uint8_t ch, GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：非阻塞轮询按键，返回按下边沿事件（20ms 消抖，低电平有效）
  * 参    数：ch 通道编号 0~5
  * 参    数：now_ms 当前系统毫秒数
  * 返 回 值：1 表示检测到一次有效按下，0 表示无新事件
  */
/* @usage 每通道每轮在 Pressed/Event/Repeat 中选一个，按下边沿 1。 */
uint8_t Key_PollPressed(uint8_t ch, uint32_t now_ms);

/**
  * 函    数：非阻塞轮询短按/长按事件（长按在达到 long_ms 时触发，松手不再补发短按）
  * 参    数：ch 通道编号 0~5
  * 参    数：now_ms 当前系统毫秒数
  * 参    数：long_ms 长按阈值（ms，传 0 默认 1500ms）
  * 返 回 值：KEY_EVT_NONE / KEY_EVT_SHORT / KEY_EVT_LONG
  */
/* @usage 枚举，短按松手触发，长按到时触发一次；不能按普通布尔成功处理。 */
uint8_t Key_PollEvent(uint8_t ch, uint32_t now_ms, uint16_t long_ms);

/**
  * 函    数：按住连发轮询（按下瞬间触发一次，按住超过 hold_ms 后每 repeat_ms 触发一次）
  */
uint8_t Key_PollRepeat(uint8_t ch, uint32_t now_ms, uint16_t hold_ms, uint16_t repeat_ms);

/**
  * 函    数：只读返回消抖后的稳定按下态（1=按住, 0=松开或未初始化，不消费边沿，适合按住保持与双键组合）
  */
/* @usage 只读稳定态，须先轮询更新；可与本轮单一 Poll 同用。 */
uint8_t Key_IsDown(uint8_t ch);

#ifdef HOST_TEST
void Key_TestSetRaw(uint8_t ch, uint8_t pressed);
void Key_TestResetAll(void);
#endif

#endif
