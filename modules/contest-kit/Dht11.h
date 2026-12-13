#ifndef __DHT11_H
#define __DHT11_H

/*
 * 警告：Dht11_Read 每次需阻塞 20ms 拉低启动 + 关全局中断约 4ms 采样 40 位数据。
 * 若同题有 PhaseSync 或高精度毫秒计时，应错开高精度任务。Poll 的节流不会缩短单次屏蔽窗口。
 */

#include "stm32f10x.h"

/**
  * 函    数：初始化 DHT11 单总线引脚
  * 参    数：port GPIO 端口（如 GPIOB）
  * 参    数：pin GPIO 引脚（如 GPIO_Pin_14）
  * 返 回 值：无
  */
void Dht11_Init(GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：解析 5 字节 DHT11 原始数据包并校验和
  * 参    数：buf 5 字节数据
  * 参    数：out_temp 输出温度整数部分指针
  * 参    数：out_humi 输出湿度整数部分指针
  * 返 回 值：1 校验通过，0 校验失败
  */
uint8_t Dht11_ParsePacket(const uint8_t buf[5], uint8_t *out_temp, uint8_t *out_humi);

/**
  * 函    数：触发并读取一次 DHT11 温湿度（带关中断临界区与微秒超时保护）
  * 参    数：out_temp 输出温度（°C）
  * 参    数：out_humi 输出湿度（%RH）
  * 返 回 值：1 读取成功，0 超时或校验失败
  */
uint8_t Dht11_Read(uint8_t *out_temp, uint8_t *out_humi);

/**
  * 函    数：带 >=1000ms 最小间隔和缓存的周期读取（采样当次仍阻塞）
  * 参    数：now_ms 当前系统毫秒数
  * 参    数：interval_ms 采样周期（小于 1000ms 自动钳位为 1000ms）
  * 参    数：out_temp 输出温度（°C）
  * 参    数：out_humi 输出湿度（%RH）
  * 返 回 值：1 表示有有效数据（含缓存），0 表示尚未成功读取过
  */
/* @usage 到点仍阻塞读且关中断；返回 1 可为旧缓存。严格时序期间避免采样。 */
uint8_t Dht11_Poll(uint32_t now_ms, uint16_t interval_ms, uint8_t *out_temp, uint8_t *out_humi);

#endif
