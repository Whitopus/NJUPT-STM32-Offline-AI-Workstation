#include "SoftTimer.h"

uint8_t HoldGate_Update(HoldGate *g, int32_t value, int32_t high, int32_t low,
                        uint32_t now_ms, uint32_t hold_ms)
{
    if (!g || low >= high) return 0U;
    if (value <= low) g->active = 0U;
    if (value < high || g->active) g->pending = 0U;
    else {
        if (!g->pending) g->since = now_ms;
        g->pending = 1U;
        if (now_ms - g->since >= hold_ms) g->active = 1U;
    }
    return g->active;
}

void SoftTimer_Init(SoftTimer *t, uint8_t mode, uint32_t target_sec, uint32_t blink_ms)
{
    if (t == 0) return;
    t->mode = mode;
    t->running = 0U;
    t->target_sec = target_sec;
    t->blink_ms = blink_ms;
    t->start_ms = 0U;
    t->paused_elapsed_ms = 0U;
    t->last_elapsed_ms = 0U;
}

void SoftTimer_Start(SoftTimer *t, uint32_t now_ms)
{
    if (t == 0) return;
    t->start_ms = now_ms;
    t->paused_elapsed_ms = 0U;
    t->last_elapsed_ms = 0U;
    t->running = 1U;
}

void SoftTimer_Pause(SoftTimer *t, uint32_t now_ms)
{
    if (t == 0 || !t->running) return;
    t->paused_elapsed_ms = (uint32_t)(now_ms - t->start_ms);
    t->last_elapsed_ms = t->paused_elapsed_ms;
    t->running = 0U;
}

void SoftTimer_Resume(SoftTimer *t, uint32_t now_ms)
{
    if (t == 0 || t->running) return;
    t->start_ms = (uint32_t)(now_ms - t->paused_elapsed_ms);
    t->running = 1U;
}

void SoftTimer_Reset(SoftTimer *t, uint32_t now_ms)
{
    if (t == 0) return;
    t->start_ms = now_ms;
    t->paused_elapsed_ms = 0U;
    t->last_elapsed_ms = 0U;
    t->running = 0U;
}

uint32_t SoftTimer_Update(SoftTimer *t, uint32_t now_ms)
{
    uint32_t elapsed;
    uint32_t cycle_ms;
    if (t == 0) return 0U;

    elapsed = t->running ? (uint32_t)(now_ms - t->start_ms) : t->paused_elapsed_ms;
    if (t->mode == SOFT_TIMER_DOWN_LOOP && t->target_sec > 0U)
    {
        cycle_ms = t->target_sec * 1000U + t->blink_ms;
        if (cycle_ms > 0U && elapsed >= cycle_ms)
        {
            uint32_t wraps = elapsed / cycle_ms;
            t->start_ms += wraps * cycle_ms;
            elapsed -= wraps * cycle_ms;
        }
    }
    t->last_elapsed_ms = elapsed;
    return SoftTimer_GetSec(t);
}

uint32_t SoftTimer_GetSec(const SoftTimer *t)
{
    uint32_t sec;
    if (t == 0) return 0U;
    sec = t->last_elapsed_ms / 1000U;
    if (t->mode == SOFT_TIMER_UP) return sec;
    if (sec >= t->target_sec) return 0U;
    return t->target_sec - sec;
}

uint16_t SoftTimer_GetMsInSec(const SoftTimer *t)
{
    if (t == 0) return 0U;
    return (uint16_t)(t->last_elapsed_ms % 1000U);
}

uint8_t SoftTimer_IsInBlinkWindow(const SoftTimer *t)
{
    if (t == 0 || !t->running || t->blink_ms == 0U) return 0U;
    return (t->last_elapsed_ms >= t->target_sec * 1000U) ? 1U : 0U;
}

uint8_t SoftTimer_IsBlinkVisible(const SoftTimer *t, uint16_t period_ms)
{
    uint32_t rel_ms;
    if (t == 0 || !SoftTimer_IsInBlinkWindow(t) || period_ms == 0U) return 1U;
    rel_ms = t->last_elapsed_ms - t->target_sec * 1000U;
    return ((rel_ms % (uint32_t)period_ms) < (uint32_t)(period_ms / 2U)) ? 1U : 0U;
}
