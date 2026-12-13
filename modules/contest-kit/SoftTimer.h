#ifndef __SOFTTIMER_H
#define __SOFTTIMER_H

#include "stm32f10x.h"

#define SOFT_TIMER_UP        0U
#define SOFT_TIMER_DOWN_ONCE 1U
#define SOFT_TIMER_DOWN_LOOP 2U

typedef struct {
    uint8_t mode;
    uint8_t running;
    uint32_t target_sec;
    uint32_t blink_ms;
    uint32_t start_ms;
    uint32_t paused_elapsed_ms;
    uint32_t last_elapsed_ms;
} SoftTimer;

/**
  * 函    数：初始化软件定时器（100% uint32_t 回绕安全）
  * 参    数：mode SOFT_TIMER_UP / DOWN_ONCE / DOWN_LOOP
  * 参    数：target_sec 目标秒数（UP 模式传 0）
  * 参    数：blink_ms DOWN_LOOP 归零后附加闪烁窗口（如 1000ms），不用传 0
  */
void SoftTimer_Init(SoftTimer *t, uint8_t mode, uint32_t target_sec, uint32_t blink_ms);
/* @usage 从零重新起算；重复命令是否重启由题面决定，勿在每轮调用。 */
void SoftTimer_Start(SoftTimer *t, uint32_t now_ms);
void SoftTimer_Pause(SoftTimer *t, uint32_t now_ms);
void SoftTimer_Resume(SoftTimer *t, uint32_t now_ms);
void SoftTimer_Reset(SoftTimer *t, uint32_t now_ms);

/**
  * 函    数：推进定时器状态，返回当前显示秒数（正计时递增，倒计时递减）
  */
/* @usage 每轮同一 now_ms。循环模式总长 target_sec*1000+blink_ms 必须落在 uint32_t。 */
uint32_t SoftTimer_Update(SoftTimer *t, uint32_t now_ms);
uint32_t SoftTimer_GetSec(const SoftTimer *t);
/* @usage 获取本计时器已过去毫秒的余数 0..999，用它联动整秒内动作。 */
uint16_t SoftTimer_GetMsInSec(const SoftTimer *t);
uint8_t SoftTimer_IsInBlinkWindow(const SoftTimer *t);
/* @usage period_ms 是完整亮灭周期；传 1000 表示各约 500ms。 */
uint8_t SoftTimer_IsBlinkVisible(const SoftTimer *t, uint16_t period_ms);

typedef struct {
    uint32_t since;
    uint8_t pending, active;
} HoldGate;

/* @usage Start with {0}. Sustain >=high for hold_ms to latch, <=low to reset. */
uint8_t HoldGate_Update(HoldGate *g, int32_t value, int32_t high, int32_t low,
                        uint32_t now_ms, uint32_t hold_ms);

#endif
