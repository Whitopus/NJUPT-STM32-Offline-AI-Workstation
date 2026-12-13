#include "Capture.h"
#include "Tick.h"

#define CAPTURE_RATE_HZ 20000U
#define CAPTURE_COUNT 2048U
static volatile uint16_t samples[CAPTURE_COUNT];

uint8_t Capture_Init(uint32_t timer_hz)
{
    GPIO_InitTypeDef pin;
    TIM_TimeBaseInitTypeDef timer;
    ADC_InitTypeDef adc;
    DMA_InitTypeDef dma;
    uint32_t start;

    if (timer_hz < 2 * CAPTURE_RATE_HZ || timer_hz % CAPTURE_RATE_HZ != 0)
        return 0;
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_ADC1, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    RCC_AHBPeriphClockCmd(RCC_AHBPeriph_DMA1, ENABLE);
    RCC_ADCCLKConfig(RCC_PCLK2_Div6);

    pin.GPIO_Pin = GPIO_Pin_4;
    pin.GPIO_Mode = GPIO_Mode_AIN;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOA, &pin);

    TIM_TimeBaseStructInit(&timer);
    timer.TIM_Period = (uint16_t)(timer_hz / CAPTURE_RATE_HZ - 1);
    TIM_TimeBaseInit(TIM3, &timer);
    TIM_SelectOutputTrigger(TIM3, TIM_TRGOSource_Update);

    ADC_StructInit(&adc);
    adc.ADC_ExternalTrigConv = ADC_ExternalTrigConv_T3_TRGO;
    ADC_Init(ADC1, &adc);
    ADC_RegularChannelConfig(ADC1, ADC_Channel_4, 1, ADC_SampleTime_55Cycles5);
    ADC_Cmd(ADC1, ENABLE);

    start = Tick_GetMs();
    ADC_ResetCalibration(ADC1);
    while (ADC_GetResetCalibrationStatus(ADC1) != RESET)
        if (Tick_HasElapsed(start, 10)) return 0;
    start = Tick_GetMs();
    ADC_StartCalibration(ADC1);
    while (ADC_GetCalibrationStatus(ADC1) != RESET)
        if (Tick_HasElapsed(start, 10)) return 0;

    DMA_StructInit(&dma);
    dma.DMA_PeripheralBaseAddr = (uint32_t)&ADC1->DR;
    dma.DMA_MemoryBaseAddr = (uint32_t)samples;
    dma.DMA_BufferSize = CAPTURE_COUNT;
    dma.DMA_MemoryInc = DMA_MemoryInc_Enable;
    dma.DMA_PeripheralDataSize = DMA_PeripheralDataSize_HalfWord;
    dma.DMA_MemoryDataSize = DMA_MemoryDataSize_HalfWord;
    dma.DMA_Priority = DMA_Priority_High;
    DMA_Init(DMA1_Channel1, &dma);
    ADC_DMACmd(ADC1, ENABLE);
    return 1;
}

void Capture_Start(void)
{
    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    TIM_Cmd(TIM3, DISABLE);
    DMA_Cmd(DMA1_Channel1, DISABLE);
    (void)ADC_GetConversionValue(ADC1);
    DMA_ClearFlag(DMA1_FLAG_GL1);
    DMA_SetCurrDataCounter(DMA1_Channel1, CAPTURE_COUNT);
    TIM_SetCounter(TIM3, 0);
    DMA_Cmd(DMA1_Channel1, ENABLE);
    ADC_ExternalTrigConvCmd(ADC1, ENABLE);
    TIM_Cmd(TIM3, ENABLE);
}

static void Measure(CaptureStats *stats)
{
    uint32_t i, sum = 0, first = 0, last = 0, periods = 0;
    uint32_t near_extremes = 0, trace_start = 0, trace_count = CAPTURE_COUNT;
    uint16_t low = 4095, high = 0, threshold, hysteresis;
    uint8_t armed = 0;
    for (i = 0; i < CAPTURE_COUNT; i++)
    {
        uint16_t v = samples[i];
        if (v < low) low = v;
        if (v > high) high = v;
        sum += v;
    }
    stats->min = low;
    stats->max = high;
    stats->mean = (uint16_t)((sum + CAPTURE_COUNT / 2) / CAPTURE_COUNT);
    stats->frequency_tenths_hz = 0;
    stats->wave = WAVE_UNKNOWN;
    if (high - low >= 16)
    {

        threshold = (uint16_t)((low + high) / 2);
        hysteresis = (uint16_t)((high - low) / 8);
        armed = samples[0] <= threshold - hysteresis;
        for (i = 1; i < CAPTURE_COUNT; i++)
        {
            if (samples[i] <= threshold - hysteresis) armed = 1;
            if (armed && samples[i - 1] < threshold && samples[i] >= threshold)
            {
                uint32_t cross = (i - 1) * 256U +
                    (threshold - samples[i - 1]) * 256U / (samples[i] - samples[i - 1]);
                if (first == 0) first = cross + 1;
                else periods++;
                last = cross + 1;
                armed = 0;
            }
        }
        if (periods != 0 && last > first)
        {
            stats->frequency_tenths_hz = (uint32_t)(((uint64_t)periods * CAPTURE_RATE_HZ * 256U * 10U +
                                           (last - first) / 2U) / (last - first));
            trace_start = (first - 1) / 256U;
            trace_count = ((last - first) * 9U) / (periods * 4U * 256U) + 1;
            if (trace_count > CAPTURE_COUNT - trace_start)
                trace_count = CAPTURE_COUNT - trace_start;
            if (low != 0 && high != 4095)
            {
                /* Expected waveforms only: count samples near either extreme over whole periods. */
                uint32_t whole_start = (first + 254U) / 256U;
                uint32_t whole_end = (last + 254U) / 256U;
                uint16_t margin = (uint16_t)((high - low) / 8U);
                for (i = whole_start; i < whole_end; i++)
                {
                    if (samples[i] <= low + margin || samples[i] >= high - margin)
                        near_extremes++;
                }
                stats->wave = 100U * near_extremes > 75U * (whole_end - whole_start) ? WAVE_SQUARE :
                              100U * near_extremes > 35U * (whole_end - whole_start) ? WAVE_SINE : WAVE_TRIANGLE;
            }
        }
    }
    for (i = 0; i < CAPTURE_TRACE_COLUMNS; i++)
        stats->trace[i] = samples[trace_start + i * (trace_count - 1U) / (CAPTURE_TRACE_COLUMNS - 1U)];

}

uint8_t Capture_Poll(CaptureStats *stats)
{
    uint8_t failed = DMA_GetFlagStatus(DMA1_FLAG_TE1) != RESET;
    if (!failed && DMA_GetFlagStatus(DMA1_FLAG_TC1) == RESET) return 0;
    Capture_Stop();
    if (failed) return 2;
    Measure(stats);
    return 1;
}

void Capture_Stop(void)
{
    TIM_Cmd(TIM3, DISABLE);
    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    DMA_Cmd(DMA1_Channel1, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_GL1);
}
