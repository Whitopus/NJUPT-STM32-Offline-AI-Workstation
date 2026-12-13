
#include "stm32f10x.h"
#include "Tick.h"

static volatile uint32_t last_edge;
static volatile uint8_t have_edge;
static volatile uint8_t enabled;
static uint8_t ready;
static uint16_t previous;

static uint16_t Sync_Width(uint16_t period, uint16_t *prior)
{
    uint16_t old = *prior;
    uint16_t difference = old > period ? old - period : period - old;
    *prior = period >= 4800 && period <= 21000 ? period : 0;
    return *prior && old && difference <= old / 8 ? period / 2 : 0;
}

void PhaseSync_Init(void)
{
    RCC_ClocksTypeDef clocks;
    GPIO_InitTypeDef pin;
    TIM_TimeBaseInitTypeDef base;
    TIM_ICInitTypeDef input;
    TIM_OCInitTypeDef output;
    TIM_BDTRInitTypeDef guard;
    NVIC_InitTypeDef irq;
    uint32_t rate;
    RCC_GetClocksFreq(&clocks);
    rate = clocks.PCLK2_Frequency;
    if (rate != clocks.HCLK_Frequency) rate *= 2;
    if (rate < 1000000U || rate % 1000000U) return;
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_TIM1 | RCC_APB2Periph_GPIOA, ENABLE);
    pin.GPIO_Pin = GPIO_Pin_8;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    pin.GPIO_Mode = GPIO_Mode_IPD;
    GPIO_Init(GPIOA, &pin);
    pin.GPIO_Pin = GPIO_Pin_11;
    pin.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &pin);
    TIM_TimeBaseStructInit(&base);
    base.TIM_Prescaler = (uint16_t)(rate / 1000000U - 1);
    base.TIM_Period = 65535;
    TIM_TimeBaseInit(TIM1, &base);
    TIM_ICStructInit(&input);
    TIM_ICInit(TIM1, &input);
    TIM_OCStructInit(&output);
    output.TIM_OCMode = TIM_OCMode_PWM1;
    output.TIM_OutputState = TIM_OutputState_Enable;
    TIM_OC4Init(TIM1, &output);
    TIM_BDTRStructInit(&guard);
    guard.TIM_OSSIState = TIM_OSSIState_Enable;
    TIM_BDTRConfig(TIM1, &guard);
    TIM_SelectInputTrigger(TIM1, TIM_TS_TI1FP1);
    TIM_SelectSlaveMode(TIM1, TIM_SlaveMode_Reset);
    irq.NVIC_IRQChannel = TIM1_CC_IRQn;
    irq.NVIC_IRQChannelPreemptionPriority = 0;
    irq.NVIC_IRQChannelSubPriority = 0;
    irq.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&irq);
    TIM_ClearFlag(TIM1, TIM_FLAG_CC1 | TIM_FLAG_CC1OF);
    TIM_ITConfig(TIM1, TIM_IT_CC1, ENABLE);
    TIM_Cmd(TIM1, ENABLE);
    ready = 1;
}

void PhaseSync_Service(uint8_t active)
{
    uint32_t mask;
    if (!ready) return;
    mask = __get_PRIMASK();
    __disable_irq();
    if (!active || !enabled || (have_edge && Tick_GetMs() - last_edge >= 26U))
    {
        TIM_CtrlPWMOutputs(TIM1, DISABLE);
        previous = 0;
        have_edge = 0;
    }
    enabled = active;
    __set_PRIMASK(mask);
}

void TIM1_CC_IRQHandler(void)
{
    uint16_t period, width = 0;
    uint8_t overcapture;
    if (TIM_GetITStatus(TIM1, TIM_IT_CC1) == RESET) return;
    overcapture = TIM_GetFlagStatus(TIM1, TIM_FLAG_CC1OF) != RESET;
    period = TIM_GetCapture1(TIM1); /* Reading CCR1 acknowledges CC1IF in input mode. */
    if (overcapture) TIM_ClearFlag(TIM1, TIM_FLAG_CC1OF);
    if (!enabled) return;
    if (have_edge && !overcapture && Tick_GetMs() - last_edge < 26U)
        width = Sync_Width(period, &previous);
    else
        previous = 0;
    last_edge = Tick_GetMs();
    have_edge = 1;
    /* Keep the normal locked rising edge in hardware. Fail closed on a late ISR. */
    if (!width || TIM_GetCounter(TIM1) >= width)
        TIM_CtrlPWMOutputs(TIM1, DISABLE);
    else
    {
        TIM_SetCompare4(TIM1, width);
        TIM_CtrlPWMOutputs(TIM1, ENABLE);
    }
}

