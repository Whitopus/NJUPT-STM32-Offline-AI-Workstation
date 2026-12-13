#include "Buzzer.h"

static uint32_t buzzer_timer_hz = 72000000U;
static uint32_t last_buzzer_hz = 0U;
static uint8_t last_buzzer_duty = 0xFFU;
static uint32_t buzzer_period_val = 1000U;
static uint8_t buzzer_active_low_mode = 0U;
static GPIO_TypeDef *buzzer_gpio_port = 0;
static uint16_t buzzer_gpio_pin = 0U;
static uint8_t buzzer_beep_active = 0U;
static uint32_t buzzer_beep_start_ms = 0U;
static uint16_t buzzer_beep_dur_ms = 0U;

uint8_t Buzzer_PinToTimCh(GPIO_TypeDef *port, uint16_t pin, uint8_t *out_tim_id, uint8_t *out_ch)
{
    if (port == 0 || out_tim_id == 0 || out_ch == 0) return 0U;
    if (port == GPIOA)
    {
        if (pin == GPIO_Pin_0) { *out_tim_id = 2U; *out_ch = 1U; return 1U; }
        if (pin == GPIO_Pin_1) { *out_tim_id = 2U; *out_ch = 2U; return 1U; }
        if (pin == GPIO_Pin_2) { *out_tim_id = 2U; *out_ch = 3U; return 1U; }
        if (pin == GPIO_Pin_3) { *out_tim_id = 2U; *out_ch = 4U; return 1U; }
        if (pin == GPIO_Pin_6) { *out_tim_id = 3U; *out_ch = 1U; return 1U; }
        if (pin == GPIO_Pin_7) { *out_tim_id = 3U; *out_ch = 2U; return 1U; }
    }
    else if (port == GPIOB)
    {
        if (pin == GPIO_Pin_0) { *out_tim_id = 3U; *out_ch = 3U; return 1U; }
        if (pin == GPIO_Pin_1) { *out_tim_id = 3U; *out_ch = 4U; return 1U; }
    }
    return 0U;
}

#ifndef HOST_TEST
static TIM_TypeDef *buzzer_tim = 0;
static uint8_t buzzer_ch = 0U;

static void buzzer_enable_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

static void buzzer_set_ccr(TIM_TypeDef *tim, uint8_t ch, uint16_t val)
{
    if (tim == 0) return;
    if (ch == 1U) TIM_SetCompare1(tim, val);
    else if (ch == 2U) TIM_SetCompare2(tim, val);
    else if (ch == 3U) TIM_SetCompare3(tim, val);
    else if (ch == 4U) TIM_SetCompare4(tim, val);
}

static void buzzer_init_oc(TIM_TypeDef *tim, uint8_t ch)
{
    TIM_OCInitTypeDef oc;
    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse = 0U;
    if (ch == 1U)
    {
        TIM_OC1Init(tim, &oc);
        TIM_OC1PreloadConfig(tim, TIM_OCPreload_Enable);
    }
    else if (ch == 2U)
    {
        TIM_OC2Init(tim, &oc);
        TIM_OC2PreloadConfig(tim, TIM_OCPreload_Enable);
    }
    else if (ch == 3U)
    {
        TIM_OC3Init(tim, &oc);
        TIM_OC3PreloadConfig(tim, TIM_OCPreload_Enable);
    }
    else if (ch == 4U)
    {
        TIM_OC4Init(tim, &oc);
        TIM_OC4PreloadConfig(tim, TIM_OCPreload_Enable);
    }
}

uint8_t Buzzer_InitPin(GPIO_TypeDef *port, uint16_t pin, uint32_t timer_hz)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    uint8_t tim_id = 0U;
    uint8_t ch = 0U;
    TIM_TypeDef *tim;

    if (!Buzzer_PinToTimCh(port, pin, &tim_id, &ch) || timer_hz == 0U) return 0U;
    if (buzzer_tim != 0 && buzzer_ch != 0U)
    {
        buzzer_set_ccr(buzzer_tim, buzzer_ch, 0U);
    }

    buzzer_enable_clk(port);
    tim = (tim_id == 2U) ? TIM2 : TIM3;
    RCC_APB1PeriphClockCmd((tim_id == 2U) ? RCC_APB1Periph_TIM2 : RCC_APB1Periph_TIM3, ENABLE);

    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);

    TIM_InternalClockConfig(tim);
    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = (uint16_t)(timer_hz / 1000000U > 0U ? (timer_hz / 1000000U - 1U) : 0U);
    tb.TIM_Period = 999U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(tim, &tb);
    buzzer_period_val = 1000U;

    buzzer_init_oc(tim, ch);
    TIM_ARRPreloadConfig(tim, ENABLE);
    TIM_GenerateEvent(tim, TIM_EventSource_Update);
    TIM_ClearFlag(tim, TIM_FLAG_Update);
    TIM_Cmd(tim, ENABLE);

    buzzer_tim = tim;
    buzzer_ch = ch;
    buzzer_active_low_mode = 0U;
    buzzer_timer_hz = timer_hz;
    last_buzzer_hz = 0U;
    last_buzzer_duty = 0xFFU;
    Buzzer_SetTone(1000U, 0U);
    return 1U;
}

void Buzzer_Init(uint32_t timer_hz)
{
    (void)Buzzer_InitPin(GPIOA, GPIO_Pin_6, timer_hz);
}

void Buzzer_InitActiveLow(GPIO_TypeDef *port, uint16_t pin)
{
    GPIO_InitTypeDef gpio;
    if (port == 0) return;

    if (buzzer_tim != 0 && buzzer_ch != 0U)
    {
        buzzer_set_ccr(buzzer_tim, buzzer_ch, 0U);
        buzzer_tim = 0;
        buzzer_ch = 0U;
    }

    buzzer_enable_clk(port);
    GPIO_SetBits(port, pin);
    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);

    buzzer_gpio_port = port;
    buzzer_gpio_pin = pin;
    buzzer_active_low_mode = 1U;
    last_buzzer_hz = 0U;
    last_buzzer_duty = 0U;
}

void Buzzer_SetTone(uint32_t hz, uint8_t duty)
{
    uint32_t divisor;
    uint32_t period;

    if (duty == 0U)
    {
        buzzer_beep_active = 0U;
    }

    if (buzzer_active_low_mode)
    {
        uint8_t on = (duty > 0U) ? 1U : 0U;
        if (on == last_buzzer_duty) return;
        last_buzzer_duty = on;
        if (on) GPIO_ResetBits(buzzer_gpio_port, buzzer_gpio_pin);
        else GPIO_SetBits(buzzer_gpio_port, buzzer_gpio_pin);
        return;
    }

    if (buzzer_tim == 0 || buzzer_ch == 0U) return;
    if (hz == 0U) hz = 1U;
    if (hz > 50000U) hz = 50000U;
    if (duty > 100U) duty = 100U;

    /* 变化门控：频率与占空比未变时绝不写寄存器 */
    if (hz == last_buzzer_hz && duty == last_buzzer_duty) return;
    if (duty == 0U && last_buzzer_hz != 0U)
    {
        buzzer_set_ccr(buzzer_tim, buzzer_ch, 0U);
        last_buzzer_duty = 0U;
        return;
    }

    if (hz != last_buzzer_hz)
    {
        divisor = (uint32_t)(((uint64_t)buzzer_timer_hz + (uint64_t)hz * 65536ULL - 1ULL) / ((uint64_t)hz * 65536ULL));
        if (divisor == 0U) divisor = 1U;
        period = (uint32_t)(((uint64_t)buzzer_timer_hz + (uint64_t)hz * (uint64_t)divisor / 2ULL) / ((uint64_t)hz * (uint64_t)divisor));
        if (period == 0U) period = 1U;
        buzzer_period_val = period;

        TIM_PrescalerConfig(buzzer_tim, (uint16_t)(divisor - 1U), TIM_PSCReloadMode_Update);
        TIM_SetAutoreload(buzzer_tim, period - 1U);
        buzzer_set_ccr(buzzer_tim, buzzer_ch, (uint16_t)((period * duty + 50U) / 100U));
        TIM_GenerateEvent(buzzer_tim, TIM_EventSource_Update);
    }
    else
    {
        /* 同频仅改占空比：只更新 CCR，绝不停定时器或清零计数器 */
        buzzer_set_ccr(buzzer_tim, buzzer_ch, (uint16_t)((buzzer_period_val * duty + 50U) / 100U));
    }
    last_buzzer_hz = hz;
    last_buzzer_duty = duty;
}

void Buzzer_ServiceDoubleBeep(uint8_t active, uint16_t ms_in_sec, uint32_t hz)
{
    uint8_t duty = 0U;
    if (active && (ms_in_sec < 200U || (ms_in_sec >= 400U && ms_in_sec < 600U)))
    {
        duty = 50U;
    }
    Buzzer_SetTone(hz, duty);
}

void Buzzer_ServicePulse(uint8_t active, uint32_t now_ms, uint16_t period_ms, uint16_t on_ms, uint32_t hz)
{
    uint8_t duty = 0U;
    if (active && period_ms > 0U && (uint16_t)(now_ms % (uint32_t)period_ms) < on_ms)
    {
        duty = 50U;
    }
    Buzzer_SetTone(hz, duty);
}
#else
void Buzzer_SetTone(uint32_t hz, uint8_t duty)
{
    if (duty == 0U)
    {
        buzzer_beep_active = 0U;
    }
    last_buzzer_hz = hz;
    last_buzzer_duty = duty;
}
#endif

void Buzzer_Beep(uint32_t hz, uint16_t duration_ms, uint32_t now_ms)
{
    if (duration_ms == 0U)
    {
        buzzer_beep_active = 0U;
        Buzzer_SetTone(0U, 0U);
        return;
    }
    Buzzer_SetTone(hz, 50U);
    buzzer_beep_start_ms = now_ms;
    buzzer_beep_dur_ms = duration_ms;
    buzzer_beep_active = 1U;
}

void Buzzer_Service(uint32_t now_ms)
{
    if (buzzer_beep_active != 0U &&
        (uint32_t)(now_ms - buzzer_beep_start_ms) >= (uint32_t)buzzer_beep_dur_ms)
    {
        buzzer_beep_active = 0U;
        Buzzer_SetTone(0U, 0U);
    }
}

uint8_t Buzzer_IsBeeping(void)
{
    return buzzer_beep_active;
}

uint16_t Buzzer_NoteToHz(uint8_t note_1_to_7)
{
    static const uint16_t table[7] = {131U, 147U, 165U, 175U, 196U, 220U, 247U};
    if (note_1_to_7 < 1U || note_1_to_7 > 7U) return 0U;
    return table[note_1_to_7 - 1U];
}

uint16_t Buzzer_NoteToHzHigh(uint8_t note_1_to_7)
{
    static const uint16_t table[7] = {1047U, 1175U, 1319U, 1397U, 1568U, 1760U, 1976U};
    if (note_1_to_7 < 1U || note_1_to_7 > 7U) return 0U;
    return table[note_1_to_7 - 1U];
}

uint8_t Buzzer_IsToneCapable(void)
{
#ifndef HOST_TEST
    return (!buzzer_active_low_mode && buzzer_tim != 0) ? 1U : 0U;
#else
    return buzzer_active_low_mode ? 0U : 1U;
#endif
}
