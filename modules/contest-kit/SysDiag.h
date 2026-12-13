#ifndef __SYS_DIAG_H
#define __SYS_DIAG_H

#include "stm32f10x.h"

/**
  * 函    数：初始化 PC13 板载心跳灯（推挽输出，默认熄灭）
  */
void SysDiag_HeartbeatInit(void);

/**
  * 函    数：非阻塞心跳服务（按 period_ms 翻转 PC13，建议 500ms）
  */
void SysDiag_HeartbeatService(uint32_t now_ms, uint32_t period_ms);

/**
  * 函    数：读取 DBGMCU->IDCODE（用于核对原装 ST 与兼容片型号）
  */
uint32_t SysDiag_ReadIdCode(void);

/**
  * 函    数：轮询 USART1 打印 HardFault 现场寄存器 (PC/LR/PSR)，不依赖中断
  * 注意事项：直接轮询写 USART1->DR，只能在 Serial_Init 之后且首次 Serial_SendString 之前使用，或在 HardFault 中使用
  */
void SysDiag_PrintFault(const uint32_t *stack);

/**
  * 函    数：检查系统时钟是否处于 HSE + PLL 状态（1=正常，0=可能已退回 HSI）
  */
uint8_t SysDiag_ClockIsHsePll(void);

/**
  * 函    数：检查 DWT 周期计数器是否已开启并实际在计数（1=正常，0=未开启或未计数）
  */
uint8_t SysDiag_DwtRunning(void);

/**
  * 函    数：轮询 USART1 打印一行启动诊断报告（CLK/DWT/ID）
  * 注意事项：直接轮询写 USART1->DR，只能在 Serial_Init 之后且首次 Serial_SendString 之前调用
  */
/* @usage Serial_Init/Delay_Init 之后调用；输出时钟与 DWT 自检字段，非题面回包。 */
void SysDiag_ReportBoot(void);

#endif

