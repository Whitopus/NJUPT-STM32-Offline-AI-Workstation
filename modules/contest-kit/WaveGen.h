#ifndef __WAVEGEN_H
#define __WAVEGEN_H

#ifdef HOST_TEST
#include <stdint.h>
typedef int GPIO_TypeDef;
#else
#include "stm32f10x.h"
#endif

#define WAVEGEN_LUT_LEN 64U

typedef enum {
    WAVEGEN_SINE = 0U,
    WAVEGEN_HALF_SQUARE = 1U,
    WAVEGEN_HALF_TRI = 2U,
    WAVEGEN_SQUARE = 3U,
    WAVEGEN_TRIANGLE = 4U,
    WAVEGEN_SAWTOOTH = 5U,
    WAVEGEN_CUSTOM = 6U
} WaveGenKind;

typedef enum {
    WAVEGEN_DAC_MCP4921 = 0U,
    WAVEGEN_DAC_TLC5615 = 1U
} WaveGenDacType;

/**
  * 函    数：纯整数生成指定波形 64 点查找表（输出 0..max_code）
  */
uint8_t WaveGen_BuildTable(uint8_t kind, uint16_t high_mv, uint16_t vref_mv,
                           uint16_t max_code, uint16_t *out_lut, uint16_t len);

/**
  * 函    数：64 位整数计算 32 位 DDS 相位增量
  */
uint32_t WaveGen_CalcPhaseStep(uint32_t hz, uint32_t sample_hz);

/**
  * 函    数：按 32 位相位高 6 位查表输出样本值
  */
uint16_t WaveGen_SampleAt(const uint16_t *lut_64, uint32_t phase32);

#ifndef HOST_TEST
/**
  * 函    数：初始化 TIM3_CH1(PA6) 100kHz PWM + 二阶 RC 低通后端
  */
/* @usage 占 TIM3/PA6，接 1k+10nF 二阶 RC；须在 TIM3_IRQHandler 调用 WaveGen_TIM3_IRQHandler。 */
uint8_t WaveGen_InitPwmRc(uint32_t timer_hz, uint16_t vref_mv);

/**
  * 函    数：初始化 TIM3 32kHz 中断 + 3 线软 SPI DAC (MCP4921/TLC5615)
  */
/* @usage 占 TIM3；支持 MCP4921(12位) / TLC5615(10位)。 */
uint8_t WaveGen_InitSpiDac(GPIO_TypeDef *cs_port, uint16_t cs_pin,
                           GPIO_TypeDef *sck_port, uint16_t sck_pin,
                           GPIO_TypeDef *mosi_port, uint16_t mosi_pin,
                           uint8_t dac_type, uint16_t vref_mv);

/**
  * 函    数：初始化片内 DAC（仅 HD/XL/CL 大容量芯片可用；F103C8 安全返回 0）
  */
uint8_t WaveGen_InitOnchipDac(uint8_t ch_1_or_2, uint16_t vref_mv);

/**
  * 函    数：双缓冲原子更新波形类型、频率(Hz)与高电平(mV)
  */
uint8_t WaveGen_SetParams(uint8_t kind, uint32_t hz, uint16_t high_mv);

/**
  * 函    数：写入自定义 64 点查找表（配合 WAVEGEN_CUSTOM）
  */
void WaveGen_SetCustomLut(const uint16_t *lut_64);

/**
  * 函    数：启动 / 停止波形输出（停机拉低输出）
  */
void WaveGen_Start(void);
void WaveGen_Stop(void);
uint8_t WaveGen_IsRunning(void);

/**
  * 函    数：TIM3 更新中断服务（在 stm32f10x_it.c 的 TIM3_IRQHandler 调用）
  */
void WaveGen_TIM3_IRQHandler(void);
#endif

#endif
