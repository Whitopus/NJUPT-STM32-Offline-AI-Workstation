#include "Periodic.h"

uint8_t Periodic_Start(Periodic *task, uint32_t now, uint32_t period_ms)
{
    if (task == 0 || period_ms == 0 || period_ms >= 0x80000000UL)
    {
        return 0;
    }
    task->anchor_ms = now;
    task->period_ms = period_ms;
    return 1;
}

uint8_t Periodic_SetPeriod(Periodic *task, uint32_t now, uint32_t period_ms)
{
    return Periodic_Start(task, now, period_ms);
}

uint8_t Periodic_Poll(Periodic *task, uint32_t now)
{
    uint32_t elapsed;
    uint32_t elapsed_periods;

    if (task == 0 || task->period_ms == 0 || task->period_ms >= 0x80000000UL)
    {
        return 0;
    }
    /* Monotonic modulo clock; true age since anchor must remain below one full wrap. */
    elapsed = now - task->anchor_ms;
    if (elapsed < task->period_ms)
    {
        return 0;
    }
    elapsed_periods = elapsed / task->period_ms;
    task->anchor_ms += elapsed_periods * task->period_ms;
    return 1;
}
