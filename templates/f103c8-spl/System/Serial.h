#ifndef __SERIAL_H
#define __SERIAL_H

/*
 * 串口收发：管理USART1的中断和收发缓冲，波特率见Config.h
 * main初始化并发送启动信息；RadarApp取出指令、提交报告
 * USART1中断转交Serial_IRQHandler处理；本模块只收发字节，不解释雷达指令
 */

/*参考来源
 * 参考Maple/libmaple的环形缓冲和中断收发分工，保留本工程整行入队的规则
 * 参考原文件见参考源码/libmaple，来源见README.txt
 */

#include "stm32f10x.h"

void Serial_Init(void);
uint8_t Serial_SendString(const char *String);
uint32_t Serial_GetDropCount(void);
uint8_t Serial_GetRxByte(uint8_t *Byte);
uint32_t Serial_GetRxDropCount(void);
void Serial_IRQHandler(void);
void Serial_TXHandler(void);

#endif
