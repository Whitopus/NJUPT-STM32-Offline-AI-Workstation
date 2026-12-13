#include "PulseGen.h"
#include "stm32f10x.h"

static volatile uint32_t pulse_tick;
static uint16_t pulse_next[PULSEGEN_MAX];

static void pulse_low(void)
{
    TIM3->DIER = 0U;
    DMA1_Channel3->CCR = 0U;
    DMA1->IFCR = DMA_IFCR_CGIF3;
    TIM3->CR1 = 0U;
    TIM3->CCER = 0U;
    TIM3->CCMR1 = TIM_CCMR1_OC1M_1 | TIM_CCMR1_OC1M_2 | TIM_CCMR1_OC1PE;
    TIM3->CCR1 = 0U;
    TIM3->EGR = TIM_EGR_UG;
    TIM3->SR = 0U;
    TIM3->CCER = TIM_CCER_CC1E;
}

uint8_t PulseGen_Init(uint32_t timer_hz, uint32_t tick_hz)
{
    GPIO_InitTypeDef gpio;
    uint32_t mask;
    if (!timer_hz || !tick_hz || timer_hz % tick_hz || timer_hz / tick_hz > 65536U) return 0U;
    mask = __get_PRIMASK();
    __disable_irq();
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    RCC_AHBPeriphClockCmd(RCC_AHBPeriph_DMA1, ENABLE);
    TIM_DeInit(TIM3);
    TIM3->PSC = timer_hz / tick_hz - 1U;
    pulse_low();
    gpio.GPIO_Pin = GPIO_Pin_6;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gpio);
    pulse_tick = tick_hz;
    NVIC_ClearPendingIRQ(DMA1_Channel3_IRQn);
    NVIC_SetPriority(DMA1_Channel3_IRQn, 2U);
    NVIC_EnableIRQ(DMA1_Channel3_IRQn);
    __set_PRIMASK(mask);
    return 1U;
}

void PulseGen_Stop(void)
{
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    if (pulse_tick) pulse_low();
    __set_PRIMASK(mask);
}

uint8_t PulseGen_Busy(void)
{
    return (uint8_t)(pulse_tick && (TIM3->CR1 & TIM_CR1_CEN));
}

uint8_t PulseGen_Burst(uint32_t hz, uint16_t duty_pm, uint16_t count)
{
    uint32_t mask, period, width, i;
    if (!hz || !duty_pm || duty_pm >= 1000U || !count || count > PULSEGEN_MAX) return 0U;
    mask = __get_PRIMASK();
    __disable_irq();
    if (PulseGen_Busy() || hz > pulse_tick || hz > 20000U) {
        __set_PRIMASK(mask);
        return 0U;
    }
    period = (pulse_tick + hz / 2U) / hz;
    if (period < 2U || period > 65536U) {
        __set_PRIMASK(mask);
        return 0U;
    }
    width = (period * duty_pm + 500U) / 1000U;
    if (!width || width >= period) {
        __set_PRIMASK(mask);
        return 0U;
    }
    pulse_low();
    /* Active compare remains zero until the first rollover. Each update
       loads the current pulse and DMA stages the NEXT one. Last stages 0. */
    TIM3->ARR = period - 1U;
    TIM3->CNT = period - 1U;
    TIM3->CCR1 = width;
    for (i = 0U; i < count - 1U; i++) pulse_next[i] = (uint16_t)width;
    pulse_next[i] = 0U;
    DMA1_Channel3->CPAR = (uint32_t)(uintptr_t)&TIM3->CCR1;
    DMA1_Channel3->CMAR = (uint32_t)(uintptr_t)pulse_next;
    DMA1_Channel3->CNDTR = count;
    __DMB();
    DMA1_Channel3->CCR = DMA_CCR1_MINC | DMA_CCR1_PSIZE_0 | DMA_CCR1_MSIZE_0 |
                         DMA_CCR1_DIR | DMA_CCR1_TCIE | DMA_CCR1_TEIE | DMA_CCR1_EN;
    TIM3->DIER = TIM_DIER_UDE;
    TIM3->CR1 = TIM_CR1_CEN;
    __set_PRIMASK(mask);
    return 1U;
}

void PulseGen_DMA_IRQHandler(void)
{
    uint32_t flags, mask = __get_PRIMASK();
    __disable_irq();
    if (pulse_tick) {
        flags = DMA1->ISR;
        if (flags & DMA_ISR_TEIF3) pulse_low();
        else if (flags & DMA_ISR_TCIF3) {
            /* TC is the START of the last pulse. Stop only at overflow.
               Even a late ISR leaves the preloaded zero in force. */
            TIM3->DIER = 0U;
            DMA1_Channel3->CCR = 0U;
            DMA1->IFCR = DMA_IFCR_CGIF3;
            TIM3->CR1 |= TIM_CR1_OPM;
        }
    }
    __set_PRIMASK(mask);
}

uint8_t PulseGen_OneShot(uint16_t high_ticks)
{
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    if (!pulse_tick || (high_ticks && PulseGen_Busy())) {
        __set_PRIMASK(mask);
        return 0U;
    }
    pulse_low();
    if (high_ticks) {
        /* PWM2 is low at CNT=0, high for CNT=1..ARR, then OPM stops low. */
        TIM3->CCER = 0U;
        TIM3->CCMR1 = TIM_CCMR1_OC1M;
        TIM3->CCR1 = 1U;
        TIM3->ARR = high_ticks;
        TIM3->EGR = TIM_EGR_UG;
        TIM3->SR = 0U;
        TIM3->CCER = TIM_CCER_CC1E;
        TIM3->CR1 = TIM_CR1_OPM | TIM_CR1_CEN;
    }
    __set_PRIMASK(mask);
    return 1U;
}
