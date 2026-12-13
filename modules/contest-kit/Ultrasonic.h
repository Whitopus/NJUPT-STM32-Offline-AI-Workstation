#ifndef __ULTRASONIC_H
#define __ULTRASONIC_H

#include "stm32f10x.h"

#define ULTRASONIC_MAX_CH 2U
/* Whole cm in 0..6553; convert at the input boundary. */
#define ULTRASONIC_CM_TO_MM(cm) ((uint16_t)((uint32_t)(cm) * 10U))

/* ---- 单路兼容 API（默认操作通道 0） ---- */

/**
  * 函    数：初始化 HC-SR04 超声波引脚（Trig 推挽输出，Echo 浮空输入）
  */
void Ultrasonic_Init(GPIO_TypeDef *trig_port, uint16_t trig_pin,
                     GPIO_TypeDef *echo_port, uint16_t echo_pin);

/**
  * 函    数：开启 Echo 引脚 EXTI 双边沿中断（推荐配合 Ultrasonic_PollAsyncMm 使用，主循环 0 等待）
  */
/* @usage 返回 1 成功；Echo 不能和其他 GPIO 设备共用同号 EXTI。先验电平。 */
uint8_t Ultrasonic_EnableExti(void);

/**
  * 函    数：在 stm32f10x_it.c 的 EXTIx_IRQHandler 中调用，锁存 Echo 上升/下降沿 DWT 周期
  */
void Ultrasonic_OnExtiIrq(void);

/**
  * 函    数：Echo 边沿纯状态机入口（供中断和宿主机回归测试调用）
  */
void Ultrasonic_OnEchoEdge(uint8_t rising, uint32_t cyc);

/**
  * 函    数：非阻塞周期测距（主循环 0 等待，60ms 节流 + 30ms 超时自动复位）
  */
/* @usage 每轮直接调，内部节流；1 才写新 mm，0 未就绪或超时。 */
uint8_t Ultrasonic_PollAsyncMm(uint32_t now_ms, uint16_t *out_mm);

/**
  * 函    数：带内置 3 点中值滤波的非阻塞测距（自动滤除单帧飞点，适合防误报）
  */
/* @usage 每轮直调，1 才写新 mm；显示 cm 用 mm/10 与 mm%10。 */
uint8_t Ultrasonic_PollAsyncMedianMm(uint32_t now_ms, uint16_t *out_mm);

/**
  * 函    数：清空 3 点中值滤波缓存并复位有效性标志
  */
void Ultrasonic_ResetFilter(void);

/**
  * 函    数：回绕安全判断距上次有效回波是否未超时（<= timeout_ms 返回 1，超时或未测过返回 0）
  */
uint8_t Ultrasonic_IsFresh(uint32_t now_ms, uint32_t timeout_ms);

/* ---- 双探头扩展 API（ch = 0..1，与单路 100% 兼容） ---- */

/**
  * 函    数：初始化指定通道 (0/1) HC-SR04 引脚
  */
void Ultrasonic_InitCh(uint8_t ch, GPIO_TypeDef *trig_port, uint16_t trig_pin,
                       GPIO_TypeDef *echo_port, uint16_t echo_pin);

/**
  * 函    数：开启指定通道 (0/1) Echo 引脚 EXTI 双边沿中断
  */
uint8_t Ultrasonic_EnableExtiCh(uint8_t ch);

/**
  * 函    数：指定通道 (0/1) Echo 边沿纯状态机入口
  */
void Ultrasonic_OnEchoEdgeCh(uint8_t ch, uint8_t rising, uint32_t cyc);

/**
  * 函    数：指定通道 (0/1) 非阻塞周期测距
  */
uint8_t Ultrasonic_PollAsyncMmCh(uint8_t ch, uint32_t now_ms, uint16_t *out_mm);

/**
  * 函    数：指定通道 (0/1) 带 3 点中值滤波的非阻塞测距
  */
uint8_t Ultrasonic_PollAsyncMedianMmCh(uint8_t ch, uint32_t now_ms, uint16_t *out_mm);

/**
  * 函    数：双探头严格交替非阻塞测距（相邻任意两次发射间隔 >= gap_ms，最小 60ms 防串扰）
  * 返 回 值：1=本次收到有效回波并已写入 *out_ch (0或1) 与 *out_mm，0=测量中或未到间隔
  */
/* @usage 两路先开 EXTI；每轮直调，勿与单路 Poll 混用，结果单位 mm。 */
uint8_t Ultrasonic_PollDualAltMm(uint32_t now_ms, uint16_t gap_ms, uint8_t *out_ch, uint16_t *out_mm);

/**
  * 函    数：判断指定通道 (0/1) 距上次有效回波是否未超时
  */
uint8_t Ultrasonic_IsFreshCh(uint8_t ch, uint32_t now_ms, uint32_t timeout_ms);

/**
  * 函    数：清空指定通道 (0/1) 中值滤波缓存并复位有效性标志
  */
void Ultrasonic_ResetFilterCh(uint8_t ch);

/* ---- 通用换算与阻塞兼容 API ---- */

uint16_t Ultrasonic_MmToCmInt(uint16_t mm);
uint8_t Ultrasonic_MmToCmDec1(uint16_t mm);
uint8_t Ultrasonic_MmToPercent(uint16_t mm, uint16_t max_cm);
uint16_t Ultrasonic_UsToMm(uint32_t echo_us);
uint16_t Ultrasonic_UsToMmTemp(uint32_t echo_us, int8_t temp_c);
uint8_t Ultrasonic_CyclesToMm(uint32_t cycles, uint32_t cycles_per_us, uint16_t *out_mm);
uint16_t Ultrasonic_Median3(uint16_t a, uint16_t b, uint16_t c);
uint8_t Ultrasonic_MeasureMm(uint16_t *out_mm);
uint8_t Ultrasonic_PollMm(uint32_t now_ms, uint16_t *out_mm);

#endif
