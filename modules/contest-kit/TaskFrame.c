#include "TaskFrame.h"
#include <string.h>

static const TaskDef *tf_table = 0;
static uint8_t tf_count = 0U;
static uint8_t tf_current = 0U;
static uint8_t tf_ready = 0U;
static void (*tf_cleanup)(void) = 0;

static uint8_t tf_step = 0U;
static uint8_t tf_step_first = 1U;
static uint32_t tf_step_enter_ms = 0U;
static uint32_t tf_task_enter_ms = 0U;

static char tf_tolower(char c)
{
    if (c >= 'A' && c <= 'Z') return (char)(c + ('a' - 'A'));
    return c;
}

static size_t tf_trimmed_len(const char *line)
{
    size_t len = strlen(line);
    while (len > 0U && (line[len - 1U] == ' ' || line[len - 1U] == '\t' ||
                        line[len - 1U] == '\r' || line[len - 1U] == '\n'))
    {
        len--;
    }
    return len;
}

static void tf_reset_substep(uint32_t now)
{
    tf_step = 0U;
    tf_step_first = 1U;
    tf_step_enter_ms = now;
    tf_task_enter_ms = now;
}

void TaskFrame_SetCleanupHook(void (*cleanup)(void))
{
    tf_cleanup = cleanup;
}

void TaskFrame_Init(const TaskDef *table, uint8_t count, uint8_t initial_id, uint32_t now)
{
    if (table == 0 || count == 0U || count > TASK_FRAME_MAX_TASKS)
    {
        tf_table = 0;
        tf_count = 0U;
        tf_current = 0U;
        tf_ready = 0U;
        tf_reset_substep(now);
        return;
    }
    if (initial_id >= count) initial_id = 0U;

    tf_table = table;
    tf_count = count;
    tf_current = initial_id;
    tf_ready = 1U;
    tf_reset_substep(now);

    if (tf_table[tf_current].enter != 0)
    {
        tf_table[tf_current].enter(now);
    }
}

uint8_t TaskFrame_Switch(uint8_t id, uint32_t now)
{
    if (!tf_ready || tf_table == 0 || id >= tf_count) return 0U;

    if (tf_table[tf_current].exit != 0)
    {
        tf_table[tf_current].exit(now);
    }
    if (tf_cleanup != 0)
    {
        tf_cleanup();
    }

    tf_current = id;
    tf_reset_substep(now);

    if (tf_table[tf_current].enter != 0)
    {
        tf_table[tf_current].enter(now);
    }
    return 1U;
}

uint8_t TaskFrame_SwitchIfChanged(uint8_t id, uint32_t now)
{
    if (!tf_ready || id >= tf_count || id == tf_current) return 0U;
    return TaskFrame_Switch(id, now);
}

uint8_t TaskFrame_SwitchNext(uint32_t now)
{
    uint8_t next_id;
    if (!tf_ready || tf_count == 0U) return 0U;
    next_id = (uint8_t)((tf_current + 1U) % tf_count);
    return TaskFrame_Switch(next_id, now);
}

uint8_t TaskFrame_SwitchPrev(uint32_t now)
{
    uint8_t prev_id;
    if (!tf_ready || tf_count == 0U) return 0U;
    prev_id = (tf_current == 0U) ? (uint8_t)(tf_count - 1U) : (uint8_t)(tf_current - 1U);
    return TaskFrame_Switch(prev_id, now);
}

uint8_t TaskFrame_HandleCommand(const char *line, uint32_t now)
{
    size_t len;
    uint8_t i;

    if (!tf_ready || tf_table == 0 || line == 0) return 0U;
    len = tf_trimmed_len(line);
    if (len == 0U) return 0U;

    for (i = 0U; i < tf_count; i++)
    {
        const char *cmd = tf_table[i].cmd;
        if (cmd != 0 && strlen(cmd) == len && strncmp(line, cmd, len) == 0)
        {
            return TaskFrame_Switch(i, now);
        }
    }
    return 0U;
}

uint8_t TaskFrame_HandleCommandNoCase(const char *line, uint32_t now)
{
    size_t len;
    uint8_t i;
    size_t j;

    if (!tf_ready || tf_table == 0 || line == 0) return 0U;
    len = tf_trimmed_len(line);
    if (len == 0U) return 0U;

    for (i = 0U; i < tf_count; i++)
    {
        const char *cmd = tf_table[i].cmd;
        if (cmd != 0 && strlen(cmd) == len)
        {
            uint8_t match = 1U;
            for (j = 0U; j < len; j++)
            {
                if (tf_tolower(line[j]) != tf_tolower(cmd[j]))
                {
                    match = 0U;
                    break;
                }
            }
            if (match)
            {
                return TaskFrame_Switch(i, now);
            }
        }
    }
    return 0U;
}

void TaskFrame_Service(uint32_t now)
{
    if (!tf_ready || tf_table == 0) return;
    if (tf_table[tf_current].service != 0)
    {
        tf_table[tf_current].service(now);
    }
}

uint8_t TaskFrame_Current(void)
{
    return tf_current;
}

uint8_t TaskFrame_Step(void)
{
    return tf_step;
}

void TaskFrame_NextStep(uint8_t next_step, uint32_t now)
{
    tf_step = next_step;
    tf_step_first = 1U;
    tf_step_enter_ms = now;
}

uint8_t TaskFrame_StepJustEntered(void)
{
    if (tf_step_first != 0U)
    {
        tf_step_first = 0U;
        return 1U;
    }
    return 0U;
}

uint8_t TaskFrame_StepElapsed(uint32_t now, uint32_t duration_ms)
{
    return ((uint32_t)(now - tf_step_enter_ms) >= duration_ms) ? 1U : 0U;
}

uint32_t TaskFrame_StepElapsedMs(uint32_t now)
{
    return (uint32_t)(now - tf_step_enter_ms);
}

uint32_t TaskFrame_StepRemainMs(uint32_t now, uint32_t duration_ms)
{
    uint32_t elapsed = (uint32_t)(now - tf_step_enter_ms);
    if (elapsed >= duration_ms) return 0U;
    return duration_ms - elapsed;
}

uint32_t TaskFrame_TaskElapsedMs(uint32_t now)
{
    return (uint32_t)(now - tf_task_enter_ms);
}

void PeriodGate_Reset(PeriodGate *g, uint32_t now)
{
    if (g == 0) return;
    g->last_ms = now;
    g->armed = 1U;
}

uint8_t PeriodGate_Ready(PeriodGate *g, uint32_t now, uint32_t period_ms)
{
    uint32_t elapsed;
    if (g == 0 || period_ms == 0U) return 0U;
    if (g->armed == 0U)
    {
        g->last_ms = now;
        g->armed = 1U;
        return 0U;
    }
    elapsed = (uint32_t)(now - g->last_ms);
    if (elapsed >= period_ms)
    {
        g->last_ms = ((elapsed - period_ms) >= period_ms) ? now : (uint32_t)(g->last_ms + period_ms);
        return 1U;
    }
    return 0U;
}

uint8_t PeriodGate_ReadyImmediate(PeriodGate *g, uint32_t now, uint32_t period_ms)
{
    if (g == 0 || period_ms == 0U) return 0U;
    if (g->armed == 0U)
    {
        g->last_ms = now;
        g->armed = 1U;
        return 1U;
    }
    return PeriodGate_Ready(g, now, period_ms);
}
