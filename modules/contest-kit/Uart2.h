#ifndef __UART2_H
#define __UART2_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

/**
  * 函    数：初始化 USART2（PA2=TX 复用推挽, PA3=RX 上拉输入, 8N1）
  * 参    数：baud_rate 波特率（如 9600 / 115200；小于 1200 默认回落 9600）
  */
/* @usage PA2 TX/PA3 RX，无重映射；向量 USART2_IRQHandler 须转发。 */
void Uart2_Init(uint32_t baud_rate);

/**
  * 函    数：运行期动态切换 USART2 波特率（先排空 TX 队列再重配）
  */
/* @usage 等待 IsTxBusy()==0 再改波特率并同步对端；切换会清掉 RX 队列。 */
void Uart2_SetBaudRate(uint32_t baud_rate);

/**
  * 函    数：非阻塞发送原始字节流（支持含 0x00 的二进制帧，最大 255 字节；1=入队，0=拒绝）
  */
/* @usage 返回 1 表示全长入队；缓冲不足返回 0，默认不得丢关键帧。 */
uint8_t Uart2_SendBytes(const uint8_t *data, uint16_t len);

/**
  * 函    数：非阻塞发送以 '\0' 结尾的字符串（1=入队，0=拒绝）
  */
uint8_t Uart2_SendString(const char *str);

/**
  * 函    数：格式化并通过 USART2 非阻塞发送（内部 128 字节安全缓冲）
  */
uint8_t Uart2_Printf(const char *fmt, ...);

/**
  * 函    数：查询 USART2 发送队列或硬件移位器是否仍在忙（1=忙，0=空闲）
  */
uint8_t Uart2_IsTxBusy(void);

/**
  * 函    数：带超时等待 USART2 发送队列与移位寄存器完全排空
  */
void Uart2_FlushTx(uint32_t timeout_ms);

/**
  * 函    数：从 USART2 接收环形缓冲取出 1 字节（1=取到，0=空）
  */
uint8_t Uart2_GetRxByte(uint8_t *out_byte);

/**
  * 函    数：查询 USART2 接收环形缓冲当前可读字节数
  */
uint16_t Uart2_RxAvailable(void);

/**
  * 函    数：读取发送拒绝次数
  */
uint32_t Uart2_GetDropCount(void);

/**
  * 函    数：读取接收溢出或帧错误丢弃次数
  */
uint32_t Uart2_GetRxDropCount(void);

/**
  * 函    数：USART2 中断处理入口（由 stm32f10x_it.c 的 USART2_IRQHandler 调用）
  */
void Uart2_IRQHandler(void);

#ifdef HOST_TEST
void Uart2_TestFeedRx(uint8_t byte);
uint8_t Uart2_TestPopTx(uint8_t *out_byte);
#endif

#endif
