#include "Breath.h"

static uint32_t breath_period_val = 36000U;
static uint32_t breath_cycle_ms = 4000U;
static uint32_t breath_start_ms = 0U;

void Breath_Init(uint32_t timer_hz, uint32_t period_ms)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;
    uint32_t divisor;
    uint32_t hz = 1000U;

    breath_cycle_ms = (period_ms >= 100U) ? period_ms : 4000U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);

    GPIO_ResetBits(GPIOA, GPIO_Pin_0);
    gpio.GPIO_Pin = GPIO_Pin_0;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    TIM_DeInit(TIM2);
    TIM_InternalClockConfig(TIM2);

    divisor = (timer_hz + hz * 65536U - 1U) / (hz * 65536U);
    if (divisor == 0U) divisor = 1U;
    breath_period_val = (timer_hz + hz * divisor / 2U) / (hz * divisor);
    if (breath_period_val == 0U) breath_period_val = 1U;

    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = (uint16_t)(divisor - 1U);
    tb.TIM_Period = breath_period_val - 1U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(TIM2, &tb);

    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    oc.TIM_OutputState = TIM_OutputState_Disable;
    oc.TIM_Pulse = 0U;
    TIM_OC1Init(TIM2, &oc);
    TIM_OC1PreloadConfig(TIM2, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM2, ENABLE);
    TIM_GenerateEvent(TIM2, TIM_EventSource_Update);
    TIM_ClearFlag(TIM2, TIM_FLAG_Update);

    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gpio);
    TIM_CCxCmd(TIM2, TIM_Channel_1, TIM_CCx_Enable);
    TIM_Cmd(TIM2, ENABLE);
}

void Breath_Start(uint32_t now_ms)
{
    breath_start_ms = now_ms;
    TIM_SetCompare1(TIM2, 0U);
}

uint8_t Breath_Service(uint32_t now_ms)
{
    uint32_t phase;
    uint32_t half;
    uint32_t down_len;
    uint8_t duty;

    half = breath_cycle_ms / 2U;
    if (half == 0U) half = 1U;
    down_len = breath_cycle_ms - half;
    if (down_len == 0U) down_len = 1U;
    phase = (uint32_t)(now_ms - breath_start_ms) % breath_cycle_ms;
    if (phase < half)
        duty = (uint8_t)(((uint64_t)phase * 100ULL) / (uint64_t)half);
    else
        duty = (uint8_t)(((uint64_t)(breath_cycle_ms - phase) * 100ULL) / (uint64_t)down_len);
    if (duty > 100U) duty = 100U;

    TIM_SetCompare1(TIM2, (breath_period_val * duty + 50U) / 100U);
    return duty;
}
