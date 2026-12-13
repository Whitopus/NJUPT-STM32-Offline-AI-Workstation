#include "Motor.h"

static GPIO_TypeDef *m_in1_port = 0;
static uint16_t m_in1_pin = 0U;
static GPIO_TypeDef *m_in2_port = 0;
static uint16_t m_in2_pin = 0U;
static uint32_t motor_period_val = 36000U;
#define MOTOR_NO_SPEED 101
static int8_t motor_last_speed = MOTOR_NO_SPEED;

static void motor_enable_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

void Motor_Init(uint32_t timer_hz, GPIO_TypeDef *in1_port, uint16_t in1_pin,
                GPIO_TypeDef *in2_port, uint16_t in2_pin)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;
    uint32_t divisor;
    uint32_t hz = 1000U;

    if (in1_port == 0 || in2_port == 0) return;
    motor_enable_clk(in1_port);
    motor_enable_clk(in2_port);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);

    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Pin = in1_pin;
    GPIO_Init(in1_port, &gpio);
    gpio.GPIO_Pin = in2_pin;
    GPIO_Init(in2_port, &gpio);
    GPIO_ResetBits(in1_port, in1_pin);
    GPIO_ResetBits(in2_port, in2_pin);

    m_in1_port = in1_port;
    m_in1_pin = in1_pin;
    m_in2_port = in2_port;
    m_in2_pin = in2_pin;

    GPIO_ResetBits(GPIOA, GPIO_Pin_6);
    gpio.GPIO_Pin = GPIO_Pin_6;
    GPIO_Init(GPIOA, &gpio);

    TIM_DeInit(TIM3);
    TIM_InternalClockConfig(TIM3);

    divisor = (timer_hz + hz * 65536U - 1U) / (hz * 65536U);
    if (divisor == 0U) divisor = 1U;
    motor_period_val = (timer_hz + hz * divisor / 2U) / (hz * divisor);
    if (motor_period_val == 0U) motor_period_val = 1U;

    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = (uint16_t)(divisor - 1U);
    tb.TIM_Period = motor_period_val - 1U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(TIM3, &tb);

    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    oc.TIM_OutputState = TIM_OutputState_Disable;
    oc.TIM_Pulse = 0U;
    TIM_OC1Init(TIM3, &oc);
    TIM_OC1PreloadConfig(TIM3, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM3, ENABLE);
    TIM_GenerateEvent(TIM3, TIM_EventSource_Update);
    TIM_ClearFlag(TIM3, TIM_FLAG_Update);

    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gpio);
    TIM_CCxCmd(TIM3, TIM_Channel_1, TIM_CCx_Enable);
    TIM_Cmd(TIM3, ENABLE);
    motor_last_speed = 0;
}

void Motor_SetSpeed(int8_t speed)
{
    uint8_t duty;
    if (m_in1_port == 0 || m_in2_port == 0) return;

    if (speed > 100) speed = 100;
    if (speed < -100) speed = -100;

    if (speed == motor_last_speed) return;

    duty = (uint8_t)((speed < 0) ? -speed : speed);
    if (motor_last_speed == MOTOR_NO_SPEED || motor_last_speed * speed <= 0)
    {
        if (speed == 0 || (motor_last_speed != MOTOR_NO_SPEED && motor_last_speed * speed < 0))
        {
            TIM_SetCompare1(TIM3, 0U);
            TIM_GenerateEvent(TIM3, TIM_EventSource_Update);
            TIM_ClearFlag(TIM3, TIM_FLAG_Update);
        }
        if (speed > 0) GPIO_SetBits(m_in1_port, m_in1_pin);
        else GPIO_ResetBits(m_in1_port, m_in1_pin);
        if (speed < 0) GPIO_SetBits(m_in2_port, m_in2_pin);
        else GPIO_ResetBits(m_in2_port, m_in2_pin);
    }
    if (speed != 0) TIM_SetCompare1(TIM3, (motor_period_val * duty + 50U) / 100U);
    motor_last_speed = speed;
}

void Motor_Brake(void)
{
    if (m_in1_port == 0 || m_in2_port == 0) return;
    TIM_SetCompare1(TIM3, 0U);
    TIM_GenerateEvent(TIM3, TIM_EventSource_Update);
    TIM_ClearFlag(TIM3, TIM_FLAG_Update);
    GPIO_SetBits(m_in1_port, m_in1_pin);
    GPIO_SetBits(m_in2_port, m_in2_pin);
    motor_last_speed = MOTOR_NO_SPEED;
}

void Motor_Coast(void)
{
    if (m_in1_port == 0 || m_in2_port == 0) return;
    GPIO_ResetBits(m_in1_port, m_in1_pin);
    GPIO_ResetBits(m_in2_port, m_in2_pin);
    TIM_SetCompare1(TIM3, motor_period_val);
    motor_last_speed = MOTOR_NO_SPEED;
}
