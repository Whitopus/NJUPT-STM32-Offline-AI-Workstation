#ifndef __TICK_H
#define __TICK_H

/*
 * 系统时间：使用SysTick产生1ms节拍，供Scheduler及各模块判断时间
 * main准备好外设和任务后调用Tick_Init，开启计数和中断
 * SysTick中断先调用Tick_OnSysTick累加时间，再调用Scanner_OnSysTick推进扫描
 */

#include "stm32f10x.h"

void Tick_Init(void);
uint32_t Tick_GetMs(void);
uint8_t Tick_HasElapsed(uint32_t Start, uint32_t Ms);
void Tick_OnSysTick(void);

#endif
