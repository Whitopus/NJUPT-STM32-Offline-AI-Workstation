#ifndef __DELAY_H
#define __DELAY_H

/*
 * 短延时：使用内核DWT计数等待，不依靠Tick的毫秒计数
 * main更新SystemCoreClock后调用Delay_Init，OLED、OLED_GFX和HC_SR04随后使用
 * 调用期间当前代码会等待；周期任务的执行间隔由Scheduler安排
 */

/*参考来源
 * DWT初始化参考zedeg94/STM32-Software_I2C_Slave例程的步骤，按本工程调整了计数启停顺序
 * 寄存器地址对照ARM的core_cm3.h；原文件见参考源码/DWT，来源见README.txt
 */

#include "stm32f10x.h"

void Delay_Init(void);
void Delay_us(uint32_t Us);
void Delay_ms(uint32_t Ms);

#endif
