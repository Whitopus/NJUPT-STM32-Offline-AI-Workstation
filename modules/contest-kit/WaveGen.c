#include "WaveGen.h"

/* 64 点高精度正弦查找表（范围 0..4095，中点 2048） */
static const uint16_t wg_sine64[WAVEGEN_LUT_LEN] = {
    2048U, 2248U, 2447U, 2642U, 2831U, 3013U, 3185U, 3347U,
    3496U, 3631U, 3750U, 3854U, 3940U, 4007U, 4056U, 4086U,
    4095U, 4086U, 4056U, 4007U, 3940U, 3854U, 3750U, 3631U,
    3496U, 3347U, 3185U, 3013U, 2831U, 2642U, 2447U, 2248U,
    2048U, 1847U, 1648U, 1453U, 1264U, 1082U,  910U,  748U,
     599U,  464U,  345U,  241U,  155U,   88U,   39U,    9U,
       0U,    9U,   39U,   88U,  155U,  241U,  345U,  464U,
     599U,  748U,  910U, 1082U, 1264U, 1453U, 1648U, 1847U
};

uint8_t WaveGen_BuildTable(uint8_t kind, uint16_t high_mv, uint16_t vref_mv,
                           uint16_t max_code, uint16_t *out_lut, uint16_t len)
{
    uint32_t peak;
    uint32_t mid;
    uint16_t i;
    uint16_t half;
    uint16_t qtr;

    if (out_lut == 0 || len == 0U || vref_mv == 0U || max_code == 0U)
    {
        return 0U;
    }
    if (kind > (uint8_t)WAVEGEN_SAWTOOTH)
    {
        return 0U;
    }
    if (high_mv > vref_mv)
    {
        high_mv = vref_mv;
    }
    peak = ((uint32_t)high_mv * (uint32_t)max_code + (uint32_t)(vref_mv / 2U)) / (uint32_t)vref_mv;
    if (peak > (uint32_t)max_code)
    {
        peak = (uint32_t)max_code;
    }
    mid = peak / 2U;
    half = (uint16_t)(len / 2U);
    qtr = (uint16_t)(len / 4U);

    for (i = 0U; i < len; i++)
    {
        uint32_t val = 0U;
        uint16_t sidx = (uint16_t)(((uint32_t)i * WAVEGEN_LUT_LEN) / len);
        if (sidx >= WAVEGEN_LUT_LEN)
        {
            sidx = WAVEGEN_LUT_LEN - 1U;
        }

        if (kind == (uint8_t)WAVEGEN_SINE)
        {
            val = ((uint32_t)wg_sine64[sidx] * peak + 2047U) / 4095U;
        }
        else if (kind == (uint8_t)WAVEGEN_HALF_SQUARE)
        {
            if (i < half)
            {
                val = peak;
            }
            else
            {
                val = ((uint32_t)wg_sine64[sidx] * peak + 2047U) / 4095U;
            }
        }
        else if (kind == (uint8_t)WAVEGEN_HALF_TRI)
        {
            if (i < half)
            {
                if (qtr == 0U)
                {
                    val = peak;
                }
                else if (i <= qtr)
                {
                    val = mid + ((peak - mid) * (uint32_t)i + (uint32_t)(qtr / 2U)) / (uint32_t)qtr;
                }
                else
                {
                    uint16_t rem = (uint16_t)(half - i);
                    val = mid + ((peak - mid) * (uint32_t)rem + (uint32_t)(qtr / 2U)) / (uint32_t)qtr;
                }
            }
            else
            {
                val = ((uint32_t)wg_sine64[sidx] * peak + 2047U) / 4095U;
            }
        }
        else if (kind == (uint8_t)WAVEGEN_SQUARE)
        {
            val = (i < half) ? peak : 0U;
        }
        else if (kind == (uint8_t)WAVEGEN_TRIANGLE)
        {
            if (i <= half)
            {
                val = (half == 0U) ? peak : (peak * (uint32_t)i + (uint32_t)(half / 2U)) / (uint32_t)half;
            }
            else
            {
                uint16_t rem2 = (uint16_t)(len - i);
                val = (half == 0U) ? 0U : (peak * (uint32_t)rem2 + (uint32_t)(half / 2U)) / (uint32_t)half;
            }
        }
        else
        {
            /* WAVEGEN_SAWTOOTH */
            val = (len <= 1U) ? 0U : (peak * (uint32_t)i + (uint32_t)((len - 1U) / 2U)) / (uint32_t)(len - 1U);
        }

        if (val > (uint32_t)max_code)
        {
            val = (uint32_t)max_code;
        }
        out_lut[i] = (uint16_t)val;
    }
    return 1U;
}

uint32_t WaveGen_CalcPhaseStep(uint32_t hz, uint32_t sample_hz)
{
    uint64_t num;
    if (hz == 0U || sample_hz == 0U)
    {
        return 0U;
    }
    num = ((uint64_t)hz << 32) + (uint64_t)(sample_hz / 2U);
    return (uint32_t)(num / (uint64_t)sample_hz);
}

uint16_t WaveGen_SampleAt(const uint16_t *lut_64, uint32_t phase32)
{
    if (lut_64 == 0)
    {
        return 0U;
    }
    return lut_64[phase32 >> 26];
}

#ifndef HOST_TEST
#define WG_BACKEND_NONE   0U
#define WG_BACKEND_PWMRC  1U
#define WG_BACKEND_SPIDAC 2U

static uint16_t wg_lut_a[WAVEGEN_LUT_LEN];
static uint16_t wg_lut_b[WAVEGEN_LUT_LEN];
static volatile uint16_t * volatile wg_active_lut = wg_lut_a;
static uint8_t wg_active_idx = 0U;
static volatile uint32_t wg_phase = 0U;
static volatile uint32_t wg_phase_step = 0U;
static volatile uint8_t wg_running = 0U;
static uint8_t wg_backend = WG_BACKEND_NONE;
static uint32_t wg_sample_hz = 100000U;
static uint16_t wg_vref_mv = 3300U;
static uint16_t wg_max_code = 719U;

static GPIO_TypeDef *wg_cs_port = 0;
static uint16_t wg_cs_pin = 0U;
static GPIO_TypeDef *wg_sck_port = 0;
static uint16_t wg_sck_pin = 0U;
static GPIO_TypeDef *wg_mosi_port = 0;
static uint16_t wg_mosi_pin = 0U;
static uint8_t wg_dac_type = (uint8_t)WAVEGEN_DAC_MCP4921;

static void wg_enable_gpio_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

static void wg_spi_write16(uint16_t word)
{
    uint8_t bit;
    wg_cs_port->BRR = wg_cs_pin;
    for (bit = 0U; bit < 16U; bit++)
    {
        if (word & 0x8000U) wg_mosi_port->BSRR = wg_mosi_pin;
        else                wg_mosi_port->BRR = wg_mosi_pin;
        wg_sck_port->BSRR = wg_sck_pin;
        word <<= 1;
        wg_sck_port->BRR = wg_sck_pin;
    }
    wg_cs_port->BSRR = wg_cs_pin;
}

static void wg_output_code(uint16_t code)
{
    if (wg_backend == WG_BACKEND_PWMRC)
    {
        TIM3->CCR1 = code;
    }
    else if (wg_backend == WG_BACKEND_SPIDAC)
    {
        uint16_t frame;
        if (wg_dac_type == (uint8_t)WAVEGEN_DAC_TLC5615)
        {
            frame = (uint16_t)((code & 0x03FFU) << 2);
        }
        else
        {
            frame = (uint16_t)(0x3000U | (code & 0x0FFFU));
        }
        wg_spi_write16(frame);
    }
}

uint8_t WaveGen_InitPwmRc(uint32_t timer_hz, uint16_t vref_mv)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;
    NVIC_InitTypeDef nvic;
    uint32_t arr;

    if (timer_hz < 100000U || vref_mv == 0U)
    {
        return 0U;
    }
    arr = timer_hz / 100000U;
    if (arr < 2U || arr > 65536U)
    {
        return 0U;
    }

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_AFIO, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);

    gpio.GPIO_Pin = GPIO_Pin_6;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    TIM_Cmd(TIM3, DISABLE);
    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = 0U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    tb.TIM_Period = (uint16_t)(arr - 1U);
    tb.TIM_ClockDivision = TIM_CKD_DIV1;
    TIM_TimeBaseInit(TIM3, &tb);

    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse = 0U;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    TIM_OC1Init(TIM3, &oc);
    TIM_OC1PreloadConfig(TIM3, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM3, ENABLE);

    nvic.NVIC_IRQChannel = TIM3_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 1U;
    nvic.NVIC_IRQChannelSubPriority = 0U;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);

    TIM_ClearITPendingBit(TIM3, TIM_IT_Update);
    TIM_ITConfig(TIM3, TIM_IT_Update, ENABLE);
    TIM_Cmd(TIM3, ENABLE);

    wg_backend = WG_BACKEND_PWMRC;
    wg_sample_hz = 100000U;
    wg_vref_mv = vref_mv;
    wg_max_code = (uint16_t)(arr - 1U);
    wg_running = 0U;
    wg_phase = 0U;
    return 1U;
}

uint8_t WaveGen_InitSpiDac(GPIO_TypeDef *cs_port, uint16_t cs_pin,
                           GPIO_TypeDef *sck_port, uint16_t sck_pin,
                           GPIO_TypeDef *mosi_port, uint16_t mosi_pin,
                           uint8_t dac_type, uint16_t vref_mv)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    NVIC_InitTypeDef nvic;

    if (cs_port == 0 || sck_port == 0 || mosi_port == 0 || vref_mv == 0U)
    {
        return 0U;
    }
    wg_enable_gpio_clk(cs_port);
    wg_enable_gpio_clk(sck_port);
    wg_enable_gpio_clk(mosi_port);

    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Pin = cs_pin;
    GPIO_Init(cs_port, &gpio);
    gpio.GPIO_Pin = sck_pin;
    GPIO_Init(sck_port, &gpio);
    gpio.GPIO_Pin = mosi_pin;
    GPIO_Init(mosi_port, &gpio);

    cs_port->BSRR = cs_pin;
    sck_port->BRR = sck_pin;
    mosi_port->BRR = mosi_pin;

    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    TIM_Cmd(TIM3, DISABLE);
    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = 0U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    tb.TIM_Period = 2249U; /* 72MHz / 2250 = 32kHz */
    TIM_TimeBaseInit(TIM3, &tb);

    nvic.NVIC_IRQChannel = TIM3_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 1U;
    nvic.NVIC_IRQChannelSubPriority = 0U;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);

    TIM_ClearITPendingBit(TIM3, TIM_IT_Update);
    TIM_ITConfig(TIM3, TIM_IT_Update, ENABLE);
    TIM_Cmd(TIM3, ENABLE);

    wg_cs_port = cs_port;
    wg_cs_pin = cs_pin;
    wg_sck_port = sck_port;
    wg_sck_pin = sck_pin;
    wg_mosi_port = mosi_port;
    wg_mosi_pin = mosi_pin;
    wg_dac_type = dac_type;
    wg_backend = WG_BACKEND_SPIDAC;
    wg_sample_hz = 32000U;
    wg_vref_mv = vref_mv;
    wg_max_code = (dac_type == (uint8_t)WAVEGEN_DAC_TLC5615) ? 1023U : 4095U;
    wg_running = 0U;
    wg_phase = 0U;
    wg_output_code(0U);
    return 1U;
}

uint8_t WaveGen_InitOnchipDac(uint8_t ch_1_or_2, uint16_t vref_mv)
{
    (void)ch_1_or_2;
    (void)vref_mv;
    /* F103C8(MD) 无片内硬件 DAC，安全返回 0 */
    return 0U;
}

uint8_t WaveGen_SetParams(uint8_t kind, uint32_t hz, uint16_t high_mv)
{
    uint16_t *back_lut;
    uint32_t step;
    uint32_t mask;

    if (wg_backend == WG_BACKEND_NONE || hz == 0U)
    {
        return 0U;
    }
    back_lut = (wg_active_idx == 0U) ? wg_lut_b : wg_lut_a;
    if (kind != (uint8_t)WAVEGEN_CUSTOM)
    {
        if (!WaveGen_BuildTable(kind, high_mv, wg_vref_mv, wg_max_code, back_lut, WAVEGEN_LUT_LEN))
        {
            return 0U;
        }
    }
    step = WaveGen_CalcPhaseStep(hz, wg_sample_hz);

    mask = __get_PRIMASK();
    __disable_irq();
    if (kind != (uint8_t)WAVEGEN_CUSTOM)
    {
        wg_active_lut = back_lut;
        wg_active_idx ^= 1U;
    }
    wg_phase_step = step;
    __set_PRIMASK(mask);
    return 1U;
}

void WaveGen_SetCustomLut(const uint16_t *lut_64)
{
    uint16_t *back_lut;
    uint16_t i;
    uint32_t mask;
    if (lut_64 == 0) return;
    back_lut = (wg_active_idx == 0U) ? wg_lut_b : wg_lut_a;
    for (i = 0U; i < WAVEGEN_LUT_LEN; i++)
    {
        uint16_t v = lut_64[i];
        back_lut[i] = (v > wg_max_code) ? wg_max_code : v;
    }
    mask = __get_PRIMASK();
    __disable_irq();
    wg_active_lut = back_lut;
    wg_active_idx ^= 1U;
    __set_PRIMASK(mask);
}

void WaveGen_Start(void)
{
    wg_phase = 0U;
    wg_running = 1U;
}

void WaveGen_Stop(void)
{
    wg_running = 0U;
    wg_output_code(0U);
}

uint8_t WaveGen_IsRunning(void)
{
    return wg_running;
}

void WaveGen_TIM3_IRQHandler(void)
{
    if ((TIM3->SR & TIM_IT_Update) != 0U)
    {
        TIM3->SR = (uint16_t)(~TIM_IT_Update);
        if (wg_running != 0U)
        {
            uint32_t ph = wg_phase;
            uint16_t code = wg_active_lut[ph >> 26];
            wg_phase = ph + wg_phase_step;
            wg_output_code(code);
        }
    }
}
#endif
