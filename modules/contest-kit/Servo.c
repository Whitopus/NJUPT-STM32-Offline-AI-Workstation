#include "Servo.h"

static uint32_t servo_ticks_per_us = 1U;

void Servo_Init(uint32_t timer_hz)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;
    uint32_t prescaler;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);

    GPIO_ResetBits(GPIOA, GPIO_Pin_0);
    gpio.GPIO_Pin = GPIO_Pin_0;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    TIM_DeInit(TIM2);
    TIM_InternalClockConfig(TIM2);

    prescaler = (timer_hz >= 1000000U) ? (timer_hz / 1000000U) : 1U;
    servo_ticks_per_us = 1U;

    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = (uint16_t)(prescaler - 1U);
    tb.TIM_Period = 20000U - 1U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    tb.TIM_ClockDivision = TIM_CKD_DIV1;
    TIM_TimeBaseInit(TIM2, &tb);

    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    oc.TIM_OutputState = TIM_OutputState_Disable;
    oc.TIM_Pulse = 1500U;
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

uint16_t Servo_SetPulseUs(uint16_t pulse_us)
{
    if (pulse_us < 500U) pulse_us = 500U;
    if (pulse_us > 2500U) pulse_us = 2500U;
    TIM_SetCompare1(TIM2, (uint32_t)pulse_us * servo_ticks_per_us);
    return pulse_us;
}

void Servo_SetAngle(uint8_t angle)
{
    uint32_t pulse_us;
    if (angle > 180U) angle = 180U;
    pulse_us = 500U + ((uint32_t)angle * 2000U + 90U) / 180U;
    (void)Servo_SetPulseUs((uint16_t)pulse_us);
}

void Servo_SetOutput(uint8_t enabled)
{
    GPIO_InitTypeDef gpio;

    TIM_CCxCmd(TIM2, TIM_Channel_1, TIM_CCx_Disable);
    GPIO_ResetBits(GPIOA, GPIO_Pin_0);
    gpio.GPIO_Pin = GPIO_Pin_0;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOA, &gpio);

    if (enabled)
    {
        gpio.GPIO_Mode = GPIO_Mode_AF_PP;
        GPIO_Init(GPIOA, &gpio);
        TIM_CCxCmd(TIM2, TIM_Channel_1, TIM_CCx_Enable);
        TIM_Cmd(TIM2, ENABLE);
    }
}
