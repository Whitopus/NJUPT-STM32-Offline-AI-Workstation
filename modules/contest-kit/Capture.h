#ifndef CAPTURE_H
#define CAPTURE_H

#ifdef HOST_TEST
#include <stdint.h>
#ifndef CAPTURE_HOST_GPIO_TYPEDEF
#define CAPTURE_HOST_GPIO_TYPEDEF
typedef int GPIO_TypeDef;
#endif
#else
#include "stm32f10x.h"
#endif

#define CAPTURE_TRACE_COLUMNS 121U

#define CAPTURE_TRIG_IDLE     0U
#define CAPTURE_TRIG_PREFILL  1U
#define CAPTURE_TRIG_ARMED    2U
#define CAPTURE_TRIG_POST     3U
#define CAPTURE_TRIG_DONE     4U

typedef enum { WAVE_UNKNOWN, WAVE_SQUARE, WAVE_SINE, WAVE_TRIANGLE, WAVE_SAWTOOTH } CaptureWave;

typedef struct {
    uint16_t min;
    uint16_t max;
    uint16_t mean;
    uint32_t frequency_tenths_hz;
    CaptureWave wave;
    uint16_t trace[CAPTURE_TRACE_COLUMNS];
    uint16_t duty_permille;
    uint16_t trig_col;
    int8_t saw_dir; /* 1=缓升陡降, -1=陡升缓降, 0=非锯齿 */
} CaptureStats;

/* ---- 纯软件分析与环形重组（支持宿主机单测） ---- */
void Capture_AnalyzeBuffer(const uint16_t *buf, uint16_t count, uint32_t rate_hz, CaptureStats *stats);
void Capture_UnwrapRing(const uint16_t *ring, uint16_t ring_len, uint16_t trig_idx,
                        uint16_t pre_n, uint16_t post_n, uint16_t *linear_out);

#ifndef HOST_TEST
/* ---- 基础 DMA 示波采集 ---- */
/* @usage 占用 ADC1、TIM3、DMA1_CH1 和 PA4；与 AdcSimple 的硬件采样互斥。 */
uint8_t Capture_Init(uint32_t timer_hz);
/* @usage 开始一帧普通 DMA；结束由 Poll 停采。切换采集模式先 Stop。 */
void Capture_Start(void);
void Capture_Stop(void);
/* @usage 0 等待，1 新帧（已停采），2 DMA 错误（已停采）；仅在 1 时用统计。 */
uint8_t Capture_Poll(CaptureStats *stats);
/* @usage 100..100000 Hz；初始化且 DMA 停止时可设。用 GetRate 读实际率。 */
uint8_t Capture_SetRate(uint32_t rate_hz);
uint32_t Capture_GetRate(void);
/* @usage 普通帧按 2048 点和当前实际速率算上限；触发等待另管。 */
uint32_t Capture_GetTimeoutMs(void);

/* ---- 分时安全读取直流引脚（不破坏 Capture 触发配置） ---- */
/* @usage 仅在停采时分时直流读数，会关 TIM3/DMA；恢复波形须重新 Start。 */
uint8_t Capture_ReadDcPinMv(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t vref_mv, uint16_t *out_mv);

/* ---- 环形预触发录波器（支持触发前 pre_ms + 触发后 post_ms 与触发指示脉冲脚） ---- */
void Capture_TrigConfig(uint16_t th_raw, uint8_t falling_edge, uint16_t pre_ms, uint16_t post_ms,
                        GPIO_TypeDef *pulse_port, uint16_t pulse_pin);
/* @usage Init/TrigConfig 后重臂；窗口会压缩至 1984 点，任务另设触发超时。 */
uint8_t Capture_TrigArm(void);
/* @usage 0 等待，1 新触发帧，2 DMA 错误；轮询勿落后整一圈 DMA。 */
uint8_t Capture_TrigPoll(CaptureStats *stats);
uint8_t Capture_TrigGetState(void);
#endif

#endif
