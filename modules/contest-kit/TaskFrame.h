#ifndef __TASK_FRAME_H
#define __TASK_FRAME_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

#define TASK_FRAME_MAX_TASKS 8U

typedef struct {
    const char *cmd;
    void (*enter)(uint32_t now);
    void (*service)(uint32_t now);
    void (*exit)(uint32_t now);
} TaskDef;

typedef struct {
    uint32_t last_ms;
    uint8_t armed;
} PeriodGate;

/**
  * 函    数：初始化多任务调度骨架并进入 initial_id 任务（最多支持 8 个任务）
  */
/* @usage 保存表指针并触发初始 Enter；表须静态存活，切题前先装清理钩子。 */
void TaskFrame_Init(const TaskDef *table, uint8_t count, uint8_t initial_id, uint32_t now);

/**
  * 函    数：注册全局安全清理钩子（切任务时按 exit -> cleanup -> enter 顺序执行，防外设残留）
  */
void TaskFrame_SetCleanupHook(void (*cleanup)(void));

/**
  * 函    数：切换到指定任务 id（先调旧任务 exit，再调 cleanup，最后调新任务 enter 并复位子步骤）
  * 返 回 值：1=成功，0=越界或未初始化
  */
/* @usage 同任务会重入；不应重启用 SwitchIfChanged。常驻业务放框架外。 */
uint8_t TaskFrame_Switch(uint8_t id, uint32_t now);

/**
  * 函    数：仅当 id 与当前任务不同时才切换（同任务不触发 Enter；串口启动/复位命令须改用 TaskFrame_Switch）
  */
uint8_t TaskFrame_SwitchIfChanged(uint8_t id, uint32_t now);

/**
  * 函    数：循环切换到下一个任务（按键切任务一行搞定）
  */
uint8_t TaskFrame_SwitchNext(uint32_t now);

/**
  * 函    数：循环切换到上一个任务
  */
uint8_t TaskFrame_SwitchPrev(uint32_t now);

/**
  * 函    数：按串口命令行精确匹配 cmd（忽略行尾空格与 \r\n，大小写敏感），匹配成功则切换并返回 1
  */
uint8_t TaskFrame_HandleCommand(const char *line, uint32_t now);

/**
  * 函    数：按串口命令行忽略 ASCII 大小写匹配 cmd（如 task1/TASK1 均可触发）
  */
uint8_t TaskFrame_HandleCommandNoCase(const char *line, uint32_t now);

/**
  * 函    数：运行当前任务的 service(now)
  */
void TaskFrame_Service(uint32_t now);

/**
  * 函    数：获取当前任务 id
  */
uint8_t TaskFrame_Current(void);

/**
  * 函    数：获取当前任务内的子步骤编号（每次进新任务自动复位为 0）
  */
uint8_t TaskFrame_Step(void);

/**
  * 函    数：切换到任务内下一个子步骤（记录入步时刻并置位 StepJustEntered 标志）
  */
void TaskFrame_NextStep(uint8_t next_step, uint32_t now);

/**
  * 函    数：判断当前子步骤是否刚进入（首次调用返回 1 并自动清零，适合只执行一次的入步动作）
  */
uint8_t TaskFrame_StepJustEntered(void);

/**
  * 函    数：uint32_t 回绕安全判断当前子步骤是否已停留 >= duration_ms
  */
uint8_t TaskFrame_StepElapsed(uint32_t now, uint32_t duration_ms);

/**
  * 函    数：uint32_t 回绕安全返回当前子步骤已停留毫秒数
  */
uint32_t TaskFrame_StepElapsedMs(uint32_t now);

/**
  * 函    数：uint32_t 回绕安全返回当前子步骤距离 duration_ms 的剩余毫秒数（自动下溢钳位 0）
  */
uint32_t TaskFrame_StepRemainMs(uint32_t now, uint32_t duration_ms);

/**
  * 函    数：uint32_t 回绕安全返回进入当前任务的总毫秒数
  */
uint32_t TaskFrame_TaskElapsedMs(uint32_t now);

/**
  * 函    数：重置周期节拍器
  */
void PeriodGate_Reset(PeriodGate *g, uint32_t now);

/**
  * 函    数：非阻塞周期节拍器（首次等待 period_ms 后触发，之后按 period_ms 周期触发，防补发风暴）
  */
/* @usage 每个独立节拍专用实例；不追补遗漏周期，不能用于精确计数。 */
uint8_t PeriodGate_Ready(PeriodGate *g, uint32_t now, uint32_t period_ms);

/**
  * 函    数：非阻塞周期节拍器（首次调用立即触发一次，之后按 period_ms 周期触发）
  */
uint8_t PeriodGate_ReadyImmediate(PeriodGate *g, uint32_t now, uint32_t period_ms);

#endif
