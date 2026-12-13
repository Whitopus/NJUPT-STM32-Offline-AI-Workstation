#ifndef __FLASH_STORE_H
#define __FLASH_STORE_H

/*
 * 警告：STM32F103 擦写内部 Flash 时 CPU 取指会被硬件挂起 20~40ms，期间全部中断（SysTick/串口/TIM1）暂停。
 * 只能在空闲或按键确认保存瞬间调用 FlashStore_Save，严禁在计时、示波器采样或主循环中频繁调用。
 */

#include "stm32f10x.h"

/**
  * 函    数：将参数结构体写入 STM32F103C8T6 内部 Flash 最后一页 (0x0800FC00)
  * 参    数：magic 魔数标识；data 数据指针；len 字节数 (1..512)
  * 返 回 值：1=成功，0=失败
  */
/* @usage 先从链接 IROM 区排除末页 0x0800FC00；仅空闲或明确确认时写。 */
uint8_t FlashStore_Save(uint32_t magic, const void *data, uint16_t len);

/**
  * 函    数：从内部 Flash 最后一页读取并校验参数结构体
  * 参    数：magic 魔数标识；data 输出缓冲区；len 期望字节数 (1..512)
  * 返 回 值：1=校验通过并已读取，0=无有效数据或校验失败
  */
/* @usage 返回 0 时装应用默认值；单页更新断电可能丢旧值和新值。 */
uint8_t FlashStore_Load(uint32_t magic, void *data, uint16_t len);

#endif
