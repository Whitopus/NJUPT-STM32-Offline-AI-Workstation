#include "PwmOut.h"

uint8_t PwmOut_Calc(uint32_t timer_hz, uint32_t hz, uint16_t duty_permille,
                    uint16_t *psc, uint16_t *arr, uint16_t *ccr)
{
    uint32_t div;
    uint32_t denom;
    uint32_t period;
    uint32_t cmp;

    if (timer_hz == 0U || hz == 0U || duty_permille > 1000U) return 0U;
    if (psc == 0 || arr == 0 || ccr == 0) return 0U;

    /* div = ceil(timer_hz / (hz * 65536))，防止 32 位乘法溢出 */
    if (hz > 0xFFFFFFFFU / 65536U)
    {
        div = 1U;
    }
    else
    {
        denom = hz * 65536U;
        div = (timer_hz + denom - 1U) / denom;
        if (div == 0U) div = 1U;
    }
    if (div > 65536U) return 0U;

    denom = hz * div;
    period = (timer_hz + denom / 2U) / denom;
    if (period < 2U) period = 2U;
    if (period > 65536U) period = 65536U;

    cmp = (period * (uint32_t)duty_permille + 500U) / 1000U;
    if (cmp > period) cmp = period;

    *psc = (uint16_t)(div - 1U);
    *arr = (uint16_t)(period - 1U);
    *ccr = (uint16_t)cmp;
    return 1U;
}

uint32_t PwmOut_GetActualHzX100(const PwmOut *p)
{
    uint16_t psc;
    uint16_t arr;
    uint16_t ccr;
    uint32_t denom;
    if (p == 0 || p->last_hz == 0U || p->timer_hz == 0U) return 0U;
    if (!PwmOut_Calc(p->timer_hz, p->last_hz, p->last_duty, &psc, &arr, &ccr)) return 0U;
    denom = ((uint32_t)psc + 1U) * ((uint32_t)arr + 1U);
    if (denom == 0U) return 0U;
    /* timer_hz * 100 可能超过 32 位，使用分段整数运算避免溢出 */
    return (p->timer_hz / denom) * 100U + ((p->timer_hz % denom) * 100U + denom / 2U) / denom;
}

#ifndef HOST_TEST
static uint8_t pwmout_resolve_pin(TIM_TypeDef *tim, uint8_t ch, GPIO_TypeDef **out_port, uint16_t *out_pin)
{
    if (tim == TIM2)
    {
        if (ch == 1U) { *out_port = GPIOA; *out_pin = GPIO_Pin_0; return 1U; }
        if (ch == 2U) { *out_port = GPIOA; *out_pin = GPIO_Pin_1; return 1U; }
        if (ch == 3U) { *out_port = GPIOA; *out_pin = GPIO_Pin_2; return 1U; }
        if (ch == 4U) { *out_port = GPIOA; *out_pin = GPIO_Pin_3; return 1U; }
    }
    else if (tim == TIM3)
    {
        if (ch == 1U) { *out_port = GPIOA; *out_pin = GPIO_Pin_6; return 1U; }
        if (ch == 2U) { *out_port = GPIOA; *out_pin = GPIO_Pin_7; return 1U; }
        if (ch == 3U) { *out_port = GPIOB; *out_pin = GPIO_Pin_0; return 1U; }
        if (ch == 4U) { *out_port = GPIOB; *out_pin = GPIO_Pin_1; return 1U; }
    }
    return 0U;
}

static void pwmout_set_ccr(TIM_TypeDef *tim, uint8_t ch, uint16_t ccr)
{
    if (ch == 1U) TIM_SetCompare1(tim, ccr);
    else if (ch == 2U) TIM_SetCompare2(tim, ccr);
    else if (ch == 3U) TIM_SetCompare3(tim, ccr);
    else if (ch == 4U) TIM_SetCompare4(tim, ccr);
}

uint8_t PwmOut_Init(PwmOut *p, TIM_TypeDef *tim, uint8_t ch, uint32_t timer_hz)
{
    GPIO_TypeDef *port = 0;
    uint16_t pin = 0U;
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;

    if (p == 0 || tim == 0 || timer_hz == 0U) return 0U;
    if (!pwmout_resolve_pin(tim, ch, &port, &pin)) return 0U;

    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);

    if (tim == TIM2) RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);
    else if (tim == TIM3) RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    else if (tim == TIM4) RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM4, ENABLE);

    /* 上电先配成推挽低电平，再切到 AF_PP 防毛刺 */
    GPIO_ResetBits(port, pin);
    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(port, &gpio);

    TIM_InternalClockConfig(tim);
    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = 0U;
    tb.TIM_Period = 999U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(tim, &tb);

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

    TIM_ARRPreloadConfig(tim, ENABLE);
    TIM_GenerateEvent(tim, TIM_EventSource_Update);
    TIM_ClearFlag(tim, TIM_FLAG_Update);

    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(port, &gpio);
    TIM_Cmd(tim, ENABLE);

    p->tim = tim;
    p->ch = ch;
    p->timer_hz = timer_hz;
    p->last_hz = 0U;
    p->last_duty = 0xFFFFU;
    p->arr = 999U;
    return 1U;
}

static void pwmout_apply(PwmOut *p, uint32_t hz, uint16_t duty_permille, uint8_t smooth)
{
    uint16_t psc = 0U;
    uint16_t arr = 0U;
    uint16_t ccr = 0U;
    uint8_t was_stopped;

    if (p == 0 || p->tim == 0) return;
    if (hz == p->last_hz && duty_permille == p->last_duty) return;
    if (!PwmOut_Calc(p->timer_hz, hz, duty_permille, &psc, &arr, &ccr)) return;

    was_stopped = (p->last_hz == 0U || p->last_duty == 0U || p->last_duty > 1000U) ? 1U : 0U;
    if (hz != p->last_hz)
    {
        if (smooth && !was_stopped) TIM_UpdateDisableConfig(p->tim, ENABLE);
        TIM_PrescalerConfig(p->tim, psc, TIM_PSCReloadMode_Update);
        TIM_SetAutoreload(p->tim, arr);
        pwmout_set_ccr(p->tim, p->ch, ccr);
        if (!smooth || was_stopped)
        {
            TIM_GenerateEvent(p->tim, TIM_EventSource_Update);
        }
        else
        {
            TIM_UpdateDisableConfig(p->tim, DISABLE);
        }
        p->arr = arr;
    }
    else
    {
        pwmout_set_ccr(p->tim, p->ch, ccr);
    }

    p->last_hz = hz;
    p->last_duty = duty_permille;
}

void PwmOut_Set(PwmOut *p, uint32_t hz, uint16_t duty_permille)
{
    pwmout_apply(p, hz, duty_permille, 0U);
}

void PwmOut_SetSmooth(PwmOut *p, uint32_t hz, uint16_t duty_permille)
{
    pwmout_apply(p, hz, duty_permille, 1U);
}

void PwmOut_SetPctSmooth(PwmOut *p, uint32_t hz, uint8_t duty_pct)
{
    if (duty_pct > 100U) duty_pct = 100U;
    PwmOut_SetSmooth(p, hz, (uint16_t)duty_pct * 10U);
}

void PwmOut_Stop(PwmOut *p)
{
    if (p == 0 || p->tim == 0) return;
    pwmout_set_ccr(p->tim, p->ch, 0U);
    p->last_duty = 0U;
}

void PwmOut_SetPct(PwmOut *p, uint32_t hz, uint8_t duty_pct)
{
    if (duty_pct > 100U) duty_pct = 100U;
    PwmOut_Set(p, hz, (uint16_t)duty_pct * 10U);
}

uint8_t PwmOut_IsRunning(const PwmOut *p)
{
    if (p == 0 || p->tim == 0) return 0U;
    return (p->last_hz > 0U && p->last_duty > 0U && p->last_duty <= 1000U) ? 1U : 0U;
}
#endif
