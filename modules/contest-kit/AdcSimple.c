#include "AdcSimple.h"
#ifndef HOST_TEST
#include "Tick.h"
#include "Delay.h"

static uint8_t adc_inited = 0U;
static uint8_t adc_last_ch = 0xFFU;
static uint8_t adc_ts_vref_on = 0U;
static uint16_t adc_pin_mask = 0U;
#endif

uint8_t AdcSimple_PinToChannel(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_ch)
{
    uint8_t idx;
    if (port == 0 || out_ch == 0) return 0U;

    if (port == GPIOA)
    {
        for (idx = 0U; idx <= 7U; idx++)
        {
            if (pin == (uint16_t)(1U << idx))
            {
                *out_ch = idx;
                return 1U;
            }
        }
    }
    else if (port == GPIOB)
    {
        if (pin == GPIO_Pin_0) { *out_ch = 8U; return 1U; }
        if (pin == GPIO_Pin_1) { *out_ch = 9U; return 1U; }
    }
    return 0U;
}

#ifndef HOST_TEST
void AdcSimple_AddChannel(GPIO_TypeDef *port, uint16_t pin)
{
    GPIO_InitTypeDef gpio;
    uint8_t ch = 0U;

    if (!AdcSimple_PinToChannel(port, pin, &ch)) return;
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);

    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_AIN;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);
    adc_pin_mask |= (uint16_t)(1U << ch);
}

uint8_t AdcSimple_InitCore(void)
{
    ADC_InitTypeDef adc;
    uint32_t start;
    uint32_t spins;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_ADC1, ENABLE);
    RCC_ADCCLKConfig(RCC_PCLK2_Div6);

    ADC_StructInit(&adc);
    adc.ADC_Mode = ADC_Mode_Independent;
    adc.ADC_DataAlign = ADC_DataAlign_Right;
    adc.ADC_ExternalTrigConv = ADC_ExternalTrigConv_None;
    adc.ADC_ContinuousConvMode = DISABLE;
    adc.ADC_ScanConvMode = DISABLE;
    adc.ADC_NbrOfChannel = 1;
    ADC_Init(ADC1, &adc);
    ADC_Cmd(ADC1, ENABLE);

    start = Tick_GetMs();
    spins = 200000U;
    ADC_ResetCalibration(ADC1);
    while (ADC_GetResetCalibrationStatus(ADC1) != RESET)
    {
        if (Tick_HasElapsed(start, 10U) || (--spins == 0U)) return 0U;
    }
    start = Tick_GetMs();
    spins = 200000U;
    ADC_StartCalibration(ADC1);
    while (ADC_GetCalibrationStatus(ADC1) != RESET)
    {
        if (Tick_HasElapsed(start, 10U) || (--spins == 0U)) return 0U;
    }
    adc_inited = 1U;
    adc_last_ch = 0xFFU;
    return 1U;
}

uint8_t AdcSimple_Init(GPIO_TypeDef *port, uint16_t pin)
{
    uint8_t ch = 0U;
    if (!AdcSimple_PinToChannel(port, pin, &ch)) return 0U;
    AdcSimple_AddChannel(port, pin);
    return AdcSimple_InitCore();
}

static uint8_t adc_convert_once(uint8_t channel, uint16_t *out_raw)
{
    uint32_t start;
    uint32_t spins;

    ADC_ClearFlag(ADC1, ADC_FLAG_EOC);
    ADC_RegularChannelConfig(ADC1, channel, 1, ADC_SampleTime_239Cycles5);
    ADC_SoftwareStartConvCmd(ADC1, ENABLE);
    start = Tick_GetMs();
    spins = 200000U;
    while (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET)
    {
        if (Tick_HasElapsed(start, 5U) || (--spins == 0U)) return 0U;
    }
    *out_raw = ADC_GetConversionValue(ADC1);
    return 1U;
}

uint8_t AdcSimple_ReadRaw(uint8_t channel, uint16_t *out_raw)
{
    uint16_t dummy = 0U;
    if (out_raw == 0 || !adc_inited) return 0U;
    if (channel > 9U && channel != 16U && channel != 17U) return 0U;
#ifndef HOST_TEST
    if (channel == 16U || channel == 17U)
    {
        static uint8_t adc_ts_en = 0U;
        if (!adc_ts_en)
        {
            ADC_TempSensorVrefintCmd(ENABLE);
            Delay_us(20U);
            adc_ts_en = 1U;
        }
    }
#endif

    /* 切通道后先做 1 次哑采样，放干采样保持电容残留电荷以消除通道间串扰 */
    if (channel != adc_last_ch)
    {
        if (!adc_convert_once(channel, &dummy)) return 0U;
        adc_last_ch = channel;
    }
    return adc_convert_once(channel, out_raw);
}

uint8_t AdcSimple_ReadAvgRaw(uint8_t channel, uint8_t samples, uint16_t *out_raw)
{
    uint32_t sum = 0U;
    uint16_t min_v = 4095U;
    uint16_t max_v = 0U;
    uint16_t v;
    uint8_t i;

    if (out_raw == 0) return 0U;
    if (samples == 0U) samples = 1U;
    if (samples > 32U) samples = 32U;

    for (i = 0U; i < samples; i++)
    {
        if (!AdcSimple_ReadRaw(channel, &v)) return 0U;
        sum += v;
        if (v < min_v) min_v = v;
        if (v > max_v) max_v = v;
    }
    if (samples >= 4U)
    {
        sum = sum - min_v - max_v;
        *out_raw = (uint16_t)((sum + (uint32_t)(samples - 2U) / 2U) / (uint32_t)(samples - 2U));
    }
    else
    {
        *out_raw = (uint16_t)((sum + (uint32_t)samples / 2U) / (uint32_t)samples);
    }
    return 1U;
}

static uint8_t adc_ensure_pin(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_ch)
{
    if (!AdcSimple_PinToChannel(port, pin, out_ch)) return 0U;
    if (!adc_inited)
    {
        if (!AdcSimple_Init(port, pin)) return 0U;
    }
    else if ((adc_pin_mask & (uint16_t)(1U << *out_ch)) == 0U)
    {
        AdcSimple_AddChannel(port, pin);
    }
    return 1U;
}

static uint8_t adc_ensure_ts_vref(void)
{
    uint16_t dummy = 0U;
    if (!adc_inited)
    {
        if (!AdcSimple_InitCore()) return 0U;
    }
    if (!adc_ts_vref_on)
    {
        ADC_TempSensorVrefintCmd(ENABLE);
        adc_ts_vref_on = 1U;
        adc_last_ch = 0xFFU;
        (void)adc_convert_once(17U, &dummy);
        (void)adc_convert_once(17U, &dummy);
    }
    return 1U;
}
#endif

uint16_t AdcSimple_RawToMv(uint16_t raw, uint16_t vref_mv)
{
    uint32_t mv;
    if (raw > 4095U) raw = 4095U;
    mv = ((uint32_t)raw * (uint32_t)vref_mv + 2047U) / 4095U;
    return (uint16_t)mv;
}

uint16_t AdcSimple_RawToPct(uint16_t raw)
{
    if (raw > 4095U) raw = 4095U;
    return (uint16_t)(((uint32_t)raw * 100U + 2047U) / 4095U);
}

uint16_t AdcSimple_MvToDec1(uint16_t mv)
{
    return (uint16_t)(((uint32_t)mv + 50U) / 100U);
}

uint16_t AdcSimple_MvToDec2(uint16_t mv)
{
    return (uint16_t)(((uint32_t)mv + 5U) / 10U);
}

uint32_t AdcSimple_ScaleDividerMv(uint16_t adc_mv, uint32_t r_top_ohm, uint32_t r_bot_ohm)
{
    uint64_t val;
    if (r_bot_ohm == 0U) return 0U;
    val = ((uint64_t)adc_mv * ((uint64_t)r_top_ohm + (uint64_t)r_bot_ohm) + (uint64_t)r_bot_ohm / 2U)
          / (uint64_t)r_bot_ohm;
    if (val > 0xFFFFFFFFULL) return 0xFFFFFFFFU;
    return (uint32_t)val;
}

int32_t AdcSimple_MapLinear(int32_t x, int32_t in_min, int32_t in_max, int32_t out_min, int32_t out_max)
{
    int64_t num;
    int64_t den;
    int64_t q;

    if (in_min == in_max) return out_min;
    if (in_min < in_max)
    {
        if (x <= in_min) return out_min;
        if (x >= in_max) return out_max;
    }
    else
    {
        if (x >= in_min) return out_min;
        if (x <= in_max) return out_max;
    }

    num = ((int64_t)x - (int64_t)in_min) * ((int64_t)out_max - (int64_t)out_min);
    den = (int64_t)in_max - (int64_t)in_min;
    if (den < 0)
    {
        num = -num;
        den = -den;
    }
    q = (num >= 0) ? ((num + den / 2) / den) : ((num - den / 2) / den);
    return (int32_t)((int64_t)out_min + q);
}

uint16_t AdcSimple_CalcVddaMv(uint16_t vrefint_raw)
{
    uint32_t vdda;
    if (vrefint_raw < 1000U || vrefint_raw > 2500U) return 0U;
    vdda = (1200UL * 4095UL + (uint32_t)vrefint_raw / 2U) / (uint32_t)vrefint_raw;
    if (vdda < 2400U) vdda = 2400U;
    if (vdda > 3600U) vdda = 3600U;
    return (uint16_t)vdda;
}

int16_t AdcSimple_CalcChipTempC10(uint16_t vsense_mv)
{
    int32_t diff = 1430L - (int32_t)vsense_mv;
    int32_t num = diff * 100L;
    int32_t delta = (num >= 0L) ? ((num + 21L) / 43L) : ((num - 21L) / 43L);
    return (int16_t)(delta + 250L);
}

void AdcFilter_Init(AdcFilter *f, uint8_t shift_1_to_4)
{
    if (f == 0) return;
    if (shift_1_to_4 < 1U) shift_1_to_4 = 1U;
    if (shift_1_to_4 > 4U) shift_1_to_4 = 4U;
    f->shift = shift_1_to_4;
    f->state = 0;
    f->initialized = 0U;
}

void AdcFilter_Reset(AdcFilter *f)
{
    if (f == 0) return;
    f->state = 0;
    f->initialized = 0U;
}

int32_t AdcFilter_Update(AdcFilter *f, int32_t sample)
{
    int64_t diff;
    if (f == 0) return sample;
    if (!f->initialized)
    {
        f->state = sample;
        f->initialized = 1U;
        return sample;
    }
    diff = (int64_t)sample - (int64_t)f->state;
    if (diff >= 0) f->state = (int32_t)((int64_t)f->state + (diff >> f->shift));
    else f->state = (int32_t)((int64_t)f->state - ((-diff) >> f->shift));
    return f->state;
}

void AdcHyst_Init(AdcHyst *h, int32_t low_th, int32_t high_th, uint8_t init_state)
{
    int32_t tmp;
    if (h == 0) return;
    if (low_th > high_th)
    {
        tmp = low_th;
        low_th = high_th;
        high_th = tmp;
    }
    h->low_th = low_th;
    h->high_th = high_th;
    h->state = init_state ? 1U : 0U;
}

uint8_t AdcHyst_Update(AdcHyst *h, int32_t val)
{
    if (h == 0) return 0U;
    if (val >= h->high_th) h->state = 1U;
    else if (val <= h->low_th) h->state = 0U;
    return h->state;
}

#ifndef HOST_TEST
uint8_t AdcSimple_ReadMv(uint8_t channel, uint8_t samples, uint16_t vref_mv, uint16_t *out_mv)
{
    uint16_t raw = 0U;
    if (out_mv == 0) return 0U;
    if (!AdcSimple_ReadAvgRaw(channel, samples, &raw)) return 0U;
    *out_mv = AdcSimple_RawToMv(raw, vref_mv);
    return 1U;
}

uint8_t AdcSimple_ReadPinRaw(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_raw)
{
    uint8_t ch = 0U;
    if (!adc_ensure_pin(port, pin, &ch)) return 0U;
    return AdcSimple_ReadAvgRaw(ch, samples, out_raw);
}

uint8_t AdcSimple_ReadPinMv(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t vref_mv, uint16_t *out_mv)
{
    uint8_t ch = 0U;
    if (!adc_ensure_pin(port, pin, &ch)) return 0U;
    return AdcSimple_ReadMv(ch, samples, vref_mv, out_mv);
}

uint8_t AdcSimple_ReadVddaMv(uint16_t *out_vdda_mv)
{
    uint16_t raw = 0U;
    uint16_t vdda;
    if (out_vdda_mv == 0) return 0U;
    if (!adc_ensure_ts_vref()) return 0U;
    if (!AdcSimple_ReadAvgRaw(17U, 8U, &raw)) return 0U;
    vdda = AdcSimple_CalcVddaMv(raw);
    if (vdda == 0U) return 0U;
    *out_vdda_mv = vdda;
    return 1U;
}

uint8_t AdcSimple_ReadPinMvAuto(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_mv)
{
    uint16_t vdda = 3300U;
    (void)AdcSimple_ReadVddaMv(&vdda);
    return AdcSimple_ReadPinMv(port, pin, samples, vdda, out_mv);
}

uint8_t AdcSimple_ReadPinPct(GPIO_TypeDef *port, uint16_t pin, uint8_t samples, uint16_t *out_pct)
{
    uint16_t raw = 0U;
    if (out_pct == 0) return 0U;
    if (!AdcSimple_ReadPinRaw(port, pin, samples, &raw)) return 0U;
    *out_pct = AdcSimple_RawToPct(raw);
    return 1U;
}

uint8_t AdcSimple_ReadMultiPinMv(GPIO_TypeDef * const *ports, const uint16_t *pins, uint8_t count,
                                 uint8_t samples, uint16_t vref_mv, uint16_t *out_mvs)
{
    uint8_t i;
    if (ports == 0 || pins == 0 || out_mvs == 0 || count == 0U) return 0U;
    for (i = 0U; i < count; i++)
    {
        if (!AdcSimple_ReadPinMv(ports[i], pins[i], samples, vref_mv, &out_mvs[i])) return 0U;
    }
    return 1U;
}

uint8_t AdcSimple_ReadChipTempC10(uint16_t vref_mv, int16_t *out_temp_c10)
{
    uint16_t mv = 0U;
    if (out_temp_c10 == 0) return 0U;
    if (vref_mv == 0U)
    {
        vref_mv = 3300U;
        (void)AdcSimple_ReadVddaMv(&vref_mv);
    }
    if (!adc_ensure_ts_vref()) return 0U;
    if (!AdcSimple_ReadMv(16U, 8U, vref_mv, &mv)) return 0U;
    *out_temp_c10 = AdcSimple_CalcChipTempC10(mv);
    return 1U;
}
#endif
