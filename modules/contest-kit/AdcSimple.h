#ifndef __ADCSIMPLE_H
#define __ADCSIMPLE_H

/*
 * 防弹级 ADC1 采集与定点换算积木：
 * 1. 仅支持 10 路外部引脚：PA0..PA7 (CH0..7)、PB0..PB1 (CH8..9)，输入严禁超过 0~3.3V（非 5V 容忍）。
 * 2. 直流/电位器/光敏/NTC 一律优先调用 AdcSimple_ReadPinMv(GPIOA, GPIO_Pin_4, ...) 或 ReadPinMvAuto，
 *    内部自动补配 AIN、切通道自动哑采样消串扰、239.5 周期高阻兼容。
 * 3. 示波器/Capture 交流题期间严禁调用 AdcSimple_Init/AddChannel/ReadXxx（会覆盖 ADC1 触发模式），
 *    但可安全调用纯软件数学函数（RawToMv/RawToPct/MvToDecX/ScaleDividerMv/MapLinear/AdcFilter/AdcHyst）。
 */

#include "stm32f10x.h"

typedef struct {
    int32_t state;
    uint8_t shift;
    uint8_t initialized;
} AdcFilter;

typedef struct {
    int32_t low_th;
    int32_t high_th;
    uint8_t state;
} AdcHyst;

/**
  * 函    数：将 (port, pin) 映射为 STM32F103 ADC1 通道号 (PA0..7->0..7, PB0..1->8..9)
  * 返 回 值：1=合法并已写入 *out_ch，0=不支持的引脚
  */
uint8_t AdcSimple_PinToChannel(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_ch);

/**
  * 函    数：仅初始化并校准 ADC1 内核（不改 GPIO，供片内基准/温度或自救使用）
  */
/* @usage 独占 ADC1 软件规则转换；示波器任务勿与 Capture 混用。 */
uint8_t AdcSimple_InitCore(void);

/**
  * 函    数：初始化 ADC1 单通道轮询采集（校验引脚合法后配 AIN 并校准，与 Capture 互斥）
  */
uint8_t AdcSimple_Init(GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：追加配置额外模拟输入引脚（校验合法后配 AIN 并记录掩码，非法引脚忽略）
  */
void AdcSimple_AddChannel(GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：单次读取指定 ADC1 通道 12 位原始值（239.5 周期 + 切通道自动哑采样消串扰 + 双重超时；返回 1=成功，0=失败）
  */
/* @usage 通道号 0..9/16/17，不能传 GPIO_Pin_x；先 InitCore。 */
uint8_t AdcSimple_ReadRaw(uint8_t channel, uint16_t *out_raw);

/**
  * 函    数：多次采样去极值均值滤波（samples>=4 时自动剔除 1 个最大和 1 个最小值，最多 32 次；返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadAvgRaw(uint8_t channel, uint8_t samples, uint16_t *out_raw);

/**
  * 函    数：一步完成去极值均值采样并换算为毫伏（参数 channel 为 ADC_Channel_x；返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadMv(uint8_t channel, uint8_t samples, uint16_t vref_mv, uint16_t *out_mv);

/**
  * 函    数：按 GPIO 引脚直接采样 12 位原始值（自动补配 AIN 与未初始化自救；返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadPinRaw(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_raw);

/**
  * 函    数：按 GPIO 引脚直接采样并换算为毫伏（推荐主力，防通道号传错；返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadPinMv(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t vref_mv, uint16_t *out_mv);

/**
  * 函    数：按 GPIO 引脚采样并用内部标称 VREFINT 估算 VDDA 后换算毫伏（失败自动回退 3300mV；返回 1=成功，0=失败）
  */
/* @usage 用 1.20V 标称 VREFINT 估算，失败回退 3300mV；精度题优先填实测 VDDA。 */
uint8_t AdcSimple_ReadPinMvAuto(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_mv);

/**
  * 函    数：按 GPIO 引脚直接采样并换算为 0..100 百分比（返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadPinPct(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_pct);

/**
  * 函    数：多路引脚依次采样并换算为毫伏（自动切通道消串扰；返回 1=成功，0=失败）
  */
uint8_t AdcSimple_ReadMultiPinMv(GPIO_TypeDef * const *ports, const uint16_t *pins, uint8_t count,
                                 uint8_t samples, uint16_t vref_mv, uint16_t *out_mvs);

/**
  * 函    数：读取内部 1.20V VREFINT 反推当前真实 VDDA 供电电压 (2400..3600mV；返回 1=成功，0=失败)
  */
/* @usage 内部参考只能估算 VDDA，且会使用 ADC1；不能与 Capture 同时调用。 */
uint8_t AdcSimple_ReadVddaMv(uint16_t *out_vdda_mv);

/**
  * 函    数：读取 STM32 片内温度传感器（vref_mv==0 时自动测 VDDA，返回 0.1°C 定点整数如 255=25.5°C；返回 1=成功，0=失败）
  */
/* @usage 返回的是片内温度估算，0.1°C，out 为有符号；需配置 Delay。 */
uint8_t AdcSimple_ReadChipTempC10(uint16_t vref_mv, int16_t *out_temp_c10);

/**
  * 函    数：将 12 位原始值换算为毫伏（四舍五入）
  */
uint16_t AdcSimple_RawToMv(uint16_t raw, uint16_t vref_mv);

/**
  * 函    数：将 12 位原始值换算为 0..100 百分比（四舍五入）
  */
uint16_t AdcSimple_RawToPct(uint16_t raw);

/**
  * 函    数：将毫伏四舍五入转为 0.1V 定点数（如 2996 -> 30，配合 %u.%u 显示 3.0V 防进位撕裂）
  */
uint16_t AdcSimple_MvToDec1(uint16_t mv);

/**
  * 函    数：将毫伏四舍五入转为 0.01V 定点数（如 2996 -> 300，配合 %u.%02u 显示 3.00V 防进位撕裂）
  */
uint16_t AdcSimple_MvToDec2(uint16_t mv);

/**
  * 函    数：电阻分压原电压还原（64 位防溢出，V_in = adc_mv * (r_top + r_bot) / r_bot）
  */
uint32_t AdcSimple_ScaleDividerMv(uint16_t adc_mv, uint32_t r_top_ohm, uint32_t r_bot_ohm);

/**
  * 函    数：带端点钳位的整数线性映射（支持正斜率与反斜率，64 位防溢出）
  */
int32_t AdcSimple_MapLinear(int32_t x, int32_t in_min, int32_t in_max, int32_t out_min, int32_t out_max);

/**
  * 函    数：由 VREFINT 原始值计算真实 VDDA (mV)，异常值返回 0
  */
uint16_t AdcSimple_CalcVddaMv(uint16_t vrefint_raw);

/**
  * 函    数：由片内温度传感器电压 (mV) 计算 0.1°C 定点温度
  */
int16_t AdcSimple_CalcChipTempC10(uint16_t vsense_mv);

/**
  * 函    数：初始化一阶指数滑动平均滤波器（shift 限幅 1..4，对应系数 1/2..1/16）
  */
void AdcFilter_Init(AdcFilter *f, uint8_t shift_1_to_4);

/**
  * 函    数：复位滤波器（下次输入首帧秒锁）
  */
void AdcFilter_Reset(AdcFilter *f);

/**
  * 函    数：输入新样本并返回滤波后数值
  */
int32_t AdcFilter_Update(AdcFilter *f, int32_t sample);

/**
  * 函    数：初始化滞回比较器（自动纠正 low_th > high_th，防临界抖动）
  */
void AdcHyst_Init(AdcHyst *h, int32_t low_th, int32_t high_th, uint8_t init_state);

/**
  * 函    数：输入当前值并更新输出状态（>=high_th 置 1，<=low_th 置 0，中间保持）
  */
uint8_t AdcHyst_Update(AdcHyst *h, int32_t val);

#endif
