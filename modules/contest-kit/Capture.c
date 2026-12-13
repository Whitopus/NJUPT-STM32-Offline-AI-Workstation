#include "Capture.h"
#ifndef HOST_TEST
#include "Tick.h"
#endif

#define CAPTURE_RATE_HZ 20000U
#define CAPTURE_COUNT   2048U

#ifndef HOST_TEST
static volatile uint16_t samples[CAPTURE_COUNT];
static uint16_t linear_frame[CAPTURE_COUNT];
static uint32_t capture_rate_hz = CAPTURE_RATE_HZ;
static uint32_t capture_timer_hz = 72000000U;

/* 环形预触发录波状态 */
static uint16_t trig_th_raw = 1861U;
static uint8_t  trig_falling = 0U;
static uint16_t trig_pre_ms = 20U;
static uint16_t trig_post_ms = 40U;
static GPIO_TypeDef *trig_pulse_port = 0;
static uint16_t trig_pulse_pin = 0U;

static uint8_t  trig_state = CAPTURE_TRIG_IDLE;
static uint16_t trig_pre_n = 400U;
static uint16_t trig_post_n = 800U;
static uint16_t trig_last_idx = 0U;
static uint16_t trig_written = 0U;
static uint16_t trig_found_idx = 0U;
static uint8_t  trig_armed_hyst = 0U;
static uint16_t trig_active_th = 1861U;
static uint8_t  trig_active_fall = 0U;
#endif

void Capture_UnwrapRing(const uint16_t *ring, uint16_t ring_len, uint16_t trig_idx,
                        uint16_t pre_n, uint16_t post_n, uint16_t *linear_out)
{
    uint16_t i;
    uint16_t start_idx;
    uint16_t total;
    if (ring == 0 || linear_out == 0 || ring_len == 0U) return;
    total = (uint16_t)(pre_n + post_n);
    if (total > ring_len) total = ring_len;
    start_idx = (uint16_t)((trig_idx + ring_len - (pre_n % ring_len)) % ring_len);
    for (i = 0U; i < total; i++)
    {
        linear_out[i] = ring[(start_idx + i) % ring_len];
    }
}

void Capture_AnalyzeBuffer(const uint16_t *buf, uint16_t count, uint32_t rate_hz, CaptureStats *stats)
{
    uint32_t i;
    uint32_t sum = 0U;
    uint32_t first = 0U;
    uint32_t last = 0U;
    uint32_t periods = 0U;
    uint32_t near_extremes = 0U;
    uint32_t high_cnt = 0U;
    uint32_t rise_cnt = 0U;
    uint32_t fall_cnt = 0U;
    uint32_t trace_start = 0U;
    uint32_t trace_count;
    uint16_t low = 4095U;
    uint16_t high = 0U;
    uint16_t threshold;
    uint16_t hysteresis;
    uint8_t armed;

    if (buf == 0 || stats == 0 || count < 2U) return;
    trace_count = count;

    for (i = 0U; i < count; i++)
    {
        uint16_t v = buf[i];
        if (v < low) low = v;
        if (v > high) high = v;
        sum += v;
    }

    stats->min = low;
    stats->max = high;
    stats->mean = (uint16_t)((sum + count / 2U) / count);
    stats->frequency_tenths_hz = 0U;
    stats->wave = WAVE_UNKNOWN;
    stats->duty_permille = 0U;
    stats->trig_col = 0U;
    stats->saw_dir = 0;

    if ((uint16_t)(high - low) >= 16U)
    {
        threshold = (uint16_t)((low + high) / 2U);
        hysteresis = (uint16_t)((high - low) / 8U);
        armed = (buf[0] <= (uint16_t)(threshold - hysteresis)) ? 1U : 0U;

        for (i = 1U; i < count; i++)
        {
            if (buf[i] <= (uint16_t)(threshold - hysteresis)) armed = 1U;
            if (armed && buf[i - 1U] < threshold && buf[i] >= threshold)
            {
                uint32_t denom = (uint32_t)(buf[i] - buf[i - 1U]);
                uint32_t cross = (i - 1U) * 256U + (denom ? ((uint32_t)(threshold - buf[i - 1U]) * 256U / denom) : 0U);
                if (first == 0U) first = cross + 1U;
                else periods++;
                last = cross + 1U;
                armed = 0U;
            }
        }

        if (periods != 0U && last > first && rate_hz > 0U)
        {
            stats->frequency_tenths_hz = (uint32_t)(((uint64_t)periods * (uint64_t)rate_hz * 256U * 10U +
                                           (last - first) / 2U) / (last - first));
            trace_start = (first - 1U) / 256U;
            trace_count = ((last - first) * 9U) / (periods * 4U * 256U) + 1U;
            if (trace_count > (uint32_t)count)
            {
                trace_count = (uint32_t)count;
                trace_start = 0U;
            }
            else if (trace_start + trace_count > (uint32_t)count)
            {
                trace_start = (uint32_t)count - trace_count;
            }

            if (high < 4095U)
            {
                uint32_t whole_start = (first + 254U) / 256U;
                uint32_t whole_end = (last + 254U) / 256U;
                if (whole_end > whole_start + 2U)
                {
                    uint32_t span = whole_end - whole_start;
                    uint32_t whole_sum = 0U;
                    uint16_t margin = (uint16_t)((high - low) / 8U);
                    uint16_t eps = (uint16_t)((high - low) / 256U);
                    uint32_t max_rf;
                    uint32_t min_rf;
                    if (eps < 1U) eps = 1U;

                    for (i = whole_start; i < whole_end; i++)
                    {
                        uint16_t v = buf[i];
                        whole_sum += v;
                        if (v <= (uint16_t)(low + margin) || v >= (uint16_t)(high - margin))
                        {
                            near_extremes++;
                        }
                        if (v >= threshold)
                        {
                            high_cnt++;
                        }
                        if (i > whole_start)
                        {
                            if (v > (uint16_t)(buf[i - 1U] + eps)) rise_cnt++;
                            else if ((uint16_t)(v + eps) < buf[i - 1U]) fall_cnt++;
                        }
                    }

                    stats->mean = (uint16_t)((whole_sum + span / 2U) / span);
                    stats->duty_permille = (uint16_t)((high_cnt * 1000U + span / 2U) / span);
                    max_rf = (rise_cnt >= fall_cnt) ? rise_cnt : fall_cnt;
                    min_rf = (rise_cnt <= fall_cnt) ? rise_cnt : fall_cnt;

                    if (100U * near_extremes > 68U * span)
                    {
                        stats->wave = WAVE_SQUARE;
                    }
                    else if ((rise_cnt > 0U && fall_cnt > 0U && max_rf * 10U >= min_rf * 22U) ||
                             (min_rf == 0U && max_rf >= 4U))
                    {
                        stats->wave = WAVE_SAWTOOTH;
                        stats->saw_dir = (rise_cnt >= fall_cnt) ? 1 : -1;
                    }
                    else if (100U * near_extremes > 35U * span)
                    {
                        stats->wave = WAVE_SINE;
                    }
                    else
                    {
                        stats->wave = WAVE_TRIANGLE;
                    }
                }
            }
        }
    }

    if (trace_count < 2U) trace_count = 2U;
    for (i = 0U; i < CAPTURE_TRACE_COLUMNS; i++)
    {
        uint32_t idx = trace_start + i * (trace_count - 1U) / (CAPTURE_TRACE_COLUMNS - 1U);
        if (idx >= count) idx = count - 1U;
        stats->trace[i] = buf[idx];
    }
}

#ifndef HOST_TEST
uint8_t Capture_Init(uint32_t timer_hz)
{
    GPIO_InitTypeDef pin;
    TIM_TimeBaseInitTypeDef timer;
    ADC_InitTypeDef adc;
    DMA_InitTypeDef dma;
    uint32_t start;

    capture_timer_hz = timer_hz;
    capture_rate_hz = CAPTURE_RATE_HZ;
    if (timer_hz < 2U * capture_rate_hz || timer_hz % capture_rate_hz != 0U) return 0U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_ADC1, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    RCC_AHBPeriphClockCmd(RCC_AHBPeriph_DMA1, ENABLE);
    RCC_ADCCLKConfig(RCC_PCLK2_Div6);

    pin.GPIO_Pin = GPIO_Pin_4;
    pin.GPIO_Mode = GPIO_Mode_AIN;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOA, &pin);

    TIM_TimeBaseStructInit(&timer);
    timer.TIM_Period = (uint16_t)(timer_hz / capture_rate_hz - 1U);
    TIM_TimeBaseInit(TIM3, &timer);
    TIM_SelectOutputTrigger(TIM3, TIM_TRGOSource_Update);

    ADC_StructInit(&adc);
    adc.ADC_ExternalTrigConv = ADC_ExternalTrigConv_T3_TRGO;
    ADC_Init(ADC1, &adc);
    ADC_RegularChannelConfig(ADC1, ADC_Channel_4, 1U, ADC_SampleTime_55Cycles5);
    ADC_Cmd(ADC1, ENABLE);

    start = Tick_GetMs();
    ADC_ResetCalibration(ADC1);
    while (ADC_GetResetCalibrationStatus(ADC1) != RESET)
        if (Tick_HasElapsed(start, 10U)) return 0U;
    start = Tick_GetMs();
    ADC_StartCalibration(ADC1);
    while (ADC_GetCalibrationStatus(ADC1) != RESET)
        if (Tick_HasElapsed(start, 10U)) return 0U;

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
    trig_state = CAPTURE_TRIG_IDLE;
    return 1U;
}

static void cap_set_dma_mode(uint32_t mode)
{
    DMA_InitTypeDef dma;
    DMA_Cmd(DMA1_Channel1, DISABLE);
    DMA_StructInit(&dma);
    dma.DMA_PeripheralBaseAddr = (uint32_t)&ADC1->DR;
    dma.DMA_MemoryBaseAddr = (uint32_t)samples;
    dma.DMA_BufferSize = CAPTURE_COUNT;
    dma.DMA_MemoryInc = DMA_MemoryInc_Enable;
    dma.DMA_PeripheralDataSize = DMA_PeripheralDataSize_HalfWord;
    dma.DMA_MemoryDataSize = DMA_MemoryDataSize_HalfWord;
    dma.DMA_Mode = mode;
    dma.DMA_Priority = DMA_Priority_High;
    DMA_Init(DMA1_Channel1, &dma);
}

void Capture_Start(void)
{
    trig_state = CAPTURE_TRIG_IDLE;
    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    TIM_Cmd(TIM3, DISABLE);
    cap_set_dma_mode(DMA_Mode_Normal);
    (void)ADC_GetConversionValue(ADC1);
    DMA_ClearFlag(DMA1_FLAG_GL1);
    DMA_SetCurrDataCounter(DMA1_Channel1, CAPTURE_COUNT);
    TIM_SetCounter(TIM3, 0U);
    DMA_Cmd(DMA1_Channel1, ENABLE);
    ADC_ExternalTrigConvCmd(ADC1, ENABLE);
    TIM_Cmd(TIM3, ENABLE);
}

void Capture_Stop(void)
{
    TIM_Cmd(TIM3, DISABLE);
    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    DMA_Cmd(DMA1_Channel1, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_GL1);
    if (trig_pulse_port != 0 && trig_pulse_pin != 0U) GPIO_ResetBits(trig_pulse_port, trig_pulse_pin);
    trig_state = CAPTURE_TRIG_IDLE;
}

uint8_t Capture_Poll(CaptureStats *stats)
{
    uint8_t failed = (DMA_GetFlagStatus(DMA1_FLAG_TE1) != RESET) ? 1U : 0U;
    if (!failed && DMA_GetFlagStatus(DMA1_FLAG_TC1) == RESET) return 0U;
    Capture_Stop();
    if (failed) return 2U;
    Capture_AnalyzeBuffer((const uint16_t *)samples, CAPTURE_COUNT, capture_rate_hz, stats);
    return 1U;
}

uint8_t Capture_SetRate(uint32_t rate_hz)
{
    uint32_t div;
    uint32_t denom;
    uint32_t period;
    uint8_t was_en;
    uint8_t was_ext;
    if (rate_hz < 100U || rate_hz > 100000U || capture_timer_hz == 0U) return 0U;
    if ((DMA1_Channel1->CCR & DMA_CCR1_EN) != 0U) return 0U;
    if (rate_hz > 0xFFFFFFFFU / 65536U) div = 1U;
    else
    {
        denom = rate_hz * 65536U;
        div = (capture_timer_hz + denom - 1U) / denom;
        if (div == 0U) div = 1U;
    }
    if (div > 65536U) return 0U;
    denom = rate_hz * div;
    period = (capture_timer_hz + denom / 2U) / denom;
    if (period < 2U || period > 65536U) return 0U;
    was_en = ((TIM3->CR1 & TIM_CR1_CEN) != 0U) ? 1U : 0U;
    was_ext = ((ADC1->CR2 & ADC_CR2_EXTTRIG) != 0U) ? 1U : 0U;
    if (was_en) TIM_Cmd(TIM3, DISABLE);
    if (was_ext) ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    TIM_PrescalerConfig(TIM3, (uint16_t)(div - 1U), TIM_PSCReloadMode_Update);
    TIM_SetAutoreload(TIM3, (uint16_t)(period - 1U));
    TIM_GenerateEvent(TIM3, TIM_EventSource_Update);
    TIM_ClearFlag(TIM3, TIM_FLAG_Update);
    if (was_ext) ADC_ExternalTrigConvCmd(ADC1, ENABLE);
    if (was_en) TIM_Cmd(TIM3, ENABLE);
    capture_rate_hz = (capture_timer_hz + (div * period) / 2U) / (div * period);
    return 1U;
}

uint32_t Capture_GetRate(void) { return capture_rate_hz; }

uint32_t Capture_GetTimeoutMs(void)
{
    if (capture_rate_hz == 0U) return 200U;
    return (uint32_t)((2048U * 1000U + capture_rate_hz - 1U) / capture_rate_hz) + 120U;
}

static uint8_t cap_pin_to_ch(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_ch)
{
    uint8_t i;
    for (i = 0U; i < 8U; i++)
    {
        if (port == GPIOA && pin == (uint16_t)(1U << i)) { *out_ch = i; return 1U; }
    }
    if (port == GPIOB && pin == GPIO_Pin_0) { *out_ch = 8U; return 1U; }
    if (port == GPIOB && pin == GPIO_Pin_1) { *out_ch = 9U; return 1U; }
    return 0U;
}

uint8_t Capture_ReadDcPinMv(GPIO_TypeDef *port, uint16_t pin, uint8_t samples_cnt, uint16_t vref_mv, uint16_t *out_mv)
{
    uint8_t ch = 0U;
    uint8_t i;
    uint16_t mn = 4095U;
    uint16_t mx = 0U;
    uint32_t sum = 0U;
    uint16_t avg;
    uint8_t ok = 1U;
    GPIO_InitTypeDef gpio;

    if (out_mv == 0 || !cap_pin_to_ch(port, pin, &ch)) return 0U;
    if (samples_cnt == 0U) samples_cnt = 1U;
    if (samples_cnt > 16U) samples_cnt = 16U;

    TIM_Cmd(TIM3, DISABLE);
    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    ADC_DMACmd(ADC1, DISABLE);
    DMA_Cmd(DMA1_Channel1, DISABLE);

    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_AIN;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);

    ADC1->CR2 &= ~ADC_CR2_EXTSEL;
    ADC1->CR2 |= ADC_ExternalTrigConv_None;

    ADC_RegularChannelConfig(ADC1, ch, 1U, ADC_SampleTime_239Cycles5);
    ADC_SoftwareStartConvCmd(ADC1, ENABLE);
    {
        uint32_t guard = 50000U;
        while (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET && guard > 0U) guard--;
        if (guard == 0U) ok = 0U;
        (void)ADC_GetConversionValue(ADC1);
    }

    for (i = 0U; ok && i < samples_cnt; i++)
    {
        uint16_t v;
        uint32_t guard = 50000U;
        ADC_ClearFlag(ADC1, ADC_FLAG_EOC);
        ADC_SoftwareStartConvCmd(ADC1, ENABLE);
        while (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET && guard > 0U) guard--;
        if (guard == 0U) { ok = 0U; break; }
        v = ADC_GetConversionValue(ADC1);
        if (v < mn) mn = v;
        if (v > mx) mx = v;
        sum += v;
    }

    if (ok)
    {
        if (samples_cnt >= 4U) avg = (uint16_t)((sum - mn - mx + (samples_cnt - 2U) / 2U) / (samples_cnt - 2U));
        else avg = (uint16_t)((sum + samples_cnt / 2U) / samples_cnt);

        *out_mv = (uint16_t)(((uint32_t)avg * (uint32_t)vref_mv + 2047U) / 4095U);
    }

    ADC_RegularChannelConfig(ADC1, ADC_Channel_4, 1U, ADC_SampleTime_55Cycles5);
    ADC1->CR2 &= ~ADC_CR2_EXTSEL;
    ADC1->CR2 |= ADC_ExternalTrigConv_T3_TRGO;
    ADC_DMACmd(ADC1, ENABLE);
    return ok;
}

void Capture_TrigConfig(uint16_t th_raw, uint8_t falling_edge, uint16_t pre_ms, uint16_t post_ms,
                        GPIO_TypeDef *pulse_port, uint16_t pulse_pin)
{
    GPIO_InitTypeDef gpio;
    trig_th_raw = (th_raw > 4095U) ? 4095U : th_raw;
    trig_falling = falling_edge ? 1U : 0U;
    trig_pre_ms = pre_ms;
    trig_post_ms = post_ms;
    trig_pulse_port = pulse_port;
    trig_pulse_pin = pulse_pin;

    if (pulse_port != 0 && pulse_pin != 0U)
    {
        if (pulse_port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
        else if (pulse_port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
        else if (pulse_port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
        GPIO_ResetBits(pulse_port, pulse_pin);
        gpio.GPIO_Pin = pulse_pin;
        gpio.GPIO_Mode = GPIO_Mode_Out_PP;
        gpio.GPIO_Speed = GPIO_Speed_50MHz;
        GPIO_Init(pulse_port, &gpio);
    }
}

uint8_t Capture_TrigArm(void)
{
    uint32_t pre = (uint32_t)trig_pre_ms * capture_rate_hz / 1000U;
    uint32_t post = (uint32_t)trig_post_ms * capture_rate_hz / 1000U;
    if (pre < 10U) pre = 10U;
    if (pre > (uint32_t)(CAPTURE_COUNT - 74U)) pre = (uint32_t)(CAPTURE_COUNT - 74U);
    if (post < 10U) post = 10U;
    if (pre + post > (uint32_t)(CAPTURE_COUNT - 64U))
    {
        post = (uint32_t)(CAPTURE_COUNT - 64U) - pre;
    }
    trig_pre_n = (uint16_t)pre;
    trig_post_n = (uint16_t)post;
    trig_active_th = trig_th_raw;
    trig_active_fall = trig_falling;
    trig_last_idx = 0U;
    trig_written = 0U;
    trig_found_idx = 0U;
    trig_armed_hyst = 0U;

    if (trig_pulse_port != 0) GPIO_ResetBits(trig_pulse_port, trig_pulse_pin);

    ADC_ExternalTrigConvCmd(ADC1, DISABLE);
    TIM_Cmd(TIM3, DISABLE);
    cap_set_dma_mode(DMA_Mode_Circular);
    (void)ADC_GetConversionValue(ADC1);
    DMA_ClearFlag(DMA1_FLAG_GL1);
    DMA_SetCurrDataCounter(DMA1_Channel1, CAPTURE_COUNT);
    TIM_SetCounter(TIM3, 0U);
    DMA_Cmd(DMA1_Channel1, ENABLE);
    ADC_ExternalTrigConvCmd(ADC1, ENABLE);
    TIM_Cmd(TIM3, ENABLE);

    trig_state = CAPTURE_TRIG_PREFILL;
    return 1U;
}

uint8_t Capture_TrigPoll(CaptureStats *stats)
{
    uint16_t cur_idx;
    uint16_t hyst = 64U;
    if (trig_state == CAPTURE_TRIG_IDLE || trig_state == CAPTURE_TRIG_DONE) return 0U;
    if (DMA_GetFlagStatus(DMA1_FLAG_TE1) != RESET)
    {
        Capture_Stop();
        return 2U;
    }

    cur_idx = (uint16_t)((CAPTURE_COUNT - DMA_GetCurrDataCounter(DMA1_Channel1)) % CAPTURE_COUNT);
    while (trig_last_idx != cur_idx)
    {
        uint16_t prev_idx = (uint16_t)((trig_last_idx + CAPTURE_COUNT - 1U) % CAPTURE_COUNT);
        uint16_t v = samples[trig_last_idx];
        uint16_t vp = samples[prev_idx];

        if (trig_state == CAPTURE_TRIG_PREFILL)
        {
            trig_written++;
            if (trig_written >= trig_pre_n)
            {
                trig_state = CAPTURE_TRIG_ARMED;
            }
        }
        else if (trig_state == CAPTURE_TRIG_ARMED)
        {
            if (trig_active_fall == 0U)
            {
                if (v <= (uint16_t)((trig_active_th > hyst) ? (trig_active_th - hyst) : 0U)) trig_armed_hyst = 1U;
                if (trig_armed_hyst && vp < trig_active_th && v >= trig_active_th)
                {
                    if (trig_pulse_port != 0) GPIO_SetBits(trig_pulse_port, trig_pulse_pin);
                    trig_found_idx = trig_last_idx;
                    trig_written = 0U;
                    trig_state = CAPTURE_TRIG_POST;
                }
            }
            else
            {
                if (v >= (uint16_t)((trig_active_th + hyst <= 4095U) ? (trig_active_th + hyst) : 4095U)) trig_armed_hyst = 1U;
                if (trig_armed_hyst && vp > trig_active_th && v <= trig_active_th)
                {
                    if (trig_pulse_port != 0) GPIO_SetBits(trig_pulse_port, trig_pulse_pin);
                    trig_found_idx = trig_last_idx;
                    trig_written = 0U;
                    trig_state = CAPTURE_TRIG_POST;
                }
            }
        }
        else if (trig_state == CAPTURE_TRIG_POST)
        {
            trig_written++;
            if (trig_written >= trig_post_n)
            {
                uint16_t total = (uint16_t)(trig_pre_n + trig_post_n);
                uint16_t i;
                TIM_Cmd(TIM3, DISABLE);
                ADC_ExternalTrigConvCmd(ADC1, DISABLE);
                DMA_Cmd(DMA1_Channel1, DISABLE);
                if (trig_pulse_port != 0) GPIO_ResetBits(trig_pulse_port, trig_pulse_pin);
                trig_state = CAPTURE_TRIG_DONE;

                Capture_UnwrapRing((const uint16_t *)samples, CAPTURE_COUNT, trig_found_idx,
                                   trig_pre_n, trig_post_n, linear_frame);
                if (stats != 0)
                {
                    Capture_AnalyzeBuffer(linear_frame, total, capture_rate_hz, stats);
                    for (i = 0U; i < CAPTURE_TRACE_COLUMNS; i++)
                    {
                        uint32_t idx = (uint32_t)i * (uint32_t)(total - 1U) / (CAPTURE_TRACE_COLUMNS - 1U);
                        stats->trace[i] = linear_frame[idx];
                    }
                    stats->trig_col = (uint16_t)((uint32_t)trig_pre_n * (CAPTURE_TRACE_COLUMNS - 1U) / (total - 1U));
                }
                return 1U;
            }
        }
        trig_last_idx = (uint16_t)((trig_last_idx + 1U) % CAPTURE_COUNT);
    }
    return 0U;
}

uint8_t Capture_TrigGetState(void) { return trig_state; }
#endif
