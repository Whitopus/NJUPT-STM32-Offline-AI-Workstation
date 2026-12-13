#ifndef __SERIAL_FMT_H
#define __SERIAL_FMT_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"

/**
  * 函    数：格式化并通过 USART1 发送字符串（内部 128 字节安全缓冲，替代不存在的 Serial_Printf）
  * 返 回 值：Serial_SendString 的返回值（1=已入队，0=缓冲满或截断）
  */
/* @usage 返回 1 已入队；关键回包判返回，按题面显式写一次 CRLF。 */
uint8_t SerialFmt_Printf(const char *fmt, ...);

/**
  * 函    数：发送标准键值对一行（如 "KEY=VAL\r\n"）
  */
/* @usage 固定格式 KEY=VAL 并已附 CRLF；不能再手工追加一行。 */
uint8_t SerialFmt_SendKeyVal(const char *key, int32_t val);

/**
  * 函    数：阻塞轮询 USART1 发送原始字节流（先排空异步队列，支持含 0x00 的 HEX 二进制帧，等待有超时）
  */
/* @usage 会轮询阻塞；仅主线程且空闲时用，别在 ISR 或实时循环调用。 */
void SerialFmt_SendBytesBlocking(const uint8_t *buf, uint16_t len);

/**
  * 函    数：256 字节缓冲阻塞格式化发送（先排空异步队列，适合长报表防截断）
  */
uint8_t SerialFmt_PrintfBlocking(const char *fmt, ...);

/**
  * 函    数：发送逗号分隔整数一行（如 "120,-35,500\r\n"，适配串口绘图器/VOFA+）
  */
uint8_t SerialFmt_SendCsvInt(const int32_t *vals, uint8_t count);
#endif

/**
  * 函    数：计算低 8 位累加和校验（供 HEX 帧合成/校验使用）
  */
uint8_t SerialFmt_CalcSum8(const uint8_t *buf, uint16_t len);

/**
  * 函    数：计算 8 位异或校验（供 HEX 帧合成/校验使用）
  */
uint8_t SerialFmt_CalcXor8(const uint8_t *buf, uint16_t len);

#endif
