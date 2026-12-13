#include "FreqCap.h"

uint8_t FreqCap_CalcEx(uint32_t tick_hz, uint16_t period_ticks, uint16_t high_ticks, uint32_t *out_hz_x10, uint16_t *out_duty_permille)
{
    uint64_t num;
    uint32_t duty;
    if (tick_hz == 0U || period_ticks < 20U || out_hz_x10 == 0 || out_duty_permille == 0) return 0U;

    num = (uint64_t)tick_hz * 10ULL + (uint64_t)(period_ticks / 2U);
    *out_hz_x10 = (uint32_t)(num / (uint64_t)period_ticks);
    duty = ((uint32_t)high_ticks * 1000U + (uint32_t)period_ticks / 2U) / (uint32_t)period_ticks;
    if (duty > 1000U) duty = 1000U;
    *out_duty_permille = (uint16_t)duty;
    return 1U;
}

uint8_t FreqCap_Calc(uint16_t period_us, uint16_t high_us, uint32_t *out_hz_x10, uint16_t *out_duty_permille)
{
    return FreqCap_CalcEx(1000000U, period_us, high_us, out_hz_x10, out_duty_permille);
}

#ifndef HOST_TEST
#include "PhaseSync.h"
#include "Tick.h"
static uint32_t fc_tick_hz = 1000000U;
static uint8_t fc_valid = 0U;
static uint32_t fc_last_ms = 0U;
static uint16_t fc_last_period_ticks = 0U;
static uint16_t fc_last_high_ticks = 0U;
static volatile uint8_t fc_armed = 0U;
static volatile uint8_t fc_fail_cnt = 0U;
static volatile uint8_t fc_tripped = 0U;
static volatile uint32_t fc_trip_ms = 0U;
static volatile uint8_t fc_cap_ready = 0U;
static volatile uint16_t fc_cap_period = 0U;
static volatile uint16_t fc_cap_high = 0U;

static void freqcap_arm(void)
{
    TIM_ITConfig(TIM1, TIM_IT_CC1, DISABLE);
    TIM_ClearFlag(TIM1, TIM_FLAG_CC1 | TIM_FLAG_CC2 | TIM_FLAG_CC1OF | TIM_FLAG_CC2OF | TIM_FLAG_Update);
    fc_cap_ready = 0U;
    fc_fail_cnt = 0U;
    fc_tripped = 0U;
    fc_armed = 1U;
    TIM_ITConfig(TIM1, TIM_IT_CC1, ENABLE);
}

static void freqcap_cc_isr(void)
{
    uint16_t sr;
    uint16_t sr2;
    uint16_t period;
    uint16_t high;

    sr = TIM1->SR;
    if ((sr & TIM_SR_CC1IF) == 0U) return;

    period = TIM1->CCR1;
    high = TIM1->CCR2;
    sr2 = TIM1->SR;
    TIM_ClearFlag(TIM1, TIM_FLAG_CC1 | TIM_FLAG_CC2 | TIM_FLAG_CC1OF | TIM_FLAG_CC2OF | TIM_FLAG_Update);

    if (fc_armed == 1U)
    {
        fc_armed = 2U;
        return;
    }
    if (fc_armed == 2U)
    {
        if ((sr & TIM_SR_CC2IF) != 0U &&
            (sr & (TIM_SR_CC1OF | TIM_SR_CC2OF | TIM_SR_UIF)) == 0U &&
            (sr2 & (TIM_SR_CC1IF | TIM_SR_CC2IF | TIM_SR_CC1OF | TIM_SR_CC2OF | TIM_SR_UIF)) == 0U &&
            high <= period)
        {
            fc_cap_period = period;
            fc_cap_high = high;
            fc_cap_ready = 1U;
            fc_armed = 0U;
            TIM_ITConfig(TIM1, TIM_IT_CC1, DISABLE);
        }
        else
        {
            fc_fail_cnt++;
            if (fc_fail_cnt >= 8U)
            {
                fc_armed = 0U;
                fc_tripped = 1U;
                fc_trip_ms = Tick_GetMs();
                TIM_ITConfig(TIM1, TIM_IT_CC1, DISABLE);
            }
            else
            {
                fc_armed = 1U;
            }
        }
    }
}

uint8_t FreqCap_InitEx(uint32_t timer_hz, uint32_t tick_hz)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef tb;
    TIM_ICInitTypeDef ic;
    NVIC_InitTypeDef nvic;
    uint32_t psc;
    uint32_t mask;

    if (tick_hz == 0U || timer_hz < tick_hz) return 0U;
    psc = timer_hz / tick_hz;
    if (psc == 0U || psc > 65536U) return 0U;

    fc_tick_hz = timer_hz / psc;
    fc_valid = 0U;
    fc_last_ms = 0U;
    fc_armed = 0U;
    fc_tripped = 0U;
    fc_trip_ms = 0U;
    fc_cap_ready = 0U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_TIM1 | RCC_APB2Periph_GPIOA, ENABLE);

    gpio.GPIO_Pin = GPIO_Pin_8;
    gpio.GPIO_Mode = GPIO_Mode_IPD;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    TIM_DeInit(TIM1);
    TIM_TimeBaseStructInit(&tb);
    tb.TIM_Prescaler = (uint16_t)(psc - 1U);
    tb.TIM_Period = 0xFFFFU;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(TIM1, &tb);

    TIM_ICStructInit(&ic);
    ic.TIM_Channel = TIM_Channel_1;
    ic.TIM_ICPolarity = TIM_ICPolarity_Rising;
    ic.TIM_ICSelection = TIM_ICSelection_DirectTI;
    ic.TIM_ICPrescaler = TIM_ICPSC_DIV1;
    ic.TIM_ICFilter = 0x04U;
    TIM_PWMIConfig(TIM1, &ic);

    TIM_SelectInputTrigger(TIM1, TIM_TS_TI1FP1);
    TIM_SelectSlaveMode(TIM1, TIM_SlaveMode_Reset);
    TIM_SelectMasterSlaveMode(TIM1, TIM_MasterSlaveMode_Enable);

    TIM_UpdateRequestConfig(TIM1, TIM_UpdateSource_Regular);

    nvic.NVIC_IRQChannel = TIM1_CC_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 1;
    nvic.NVIC_IRQChannelSubPriority = 0;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
    PhaseSync_SetCcHook(freqcap_cc_isr);

    TIM_Cmd(TIM1, ENABLE);
    mask = __get_PRIMASK();
    __disable_irq();
    freqcap_arm();
    __set_PRIMASK(mask);
    return 1U;
}

uint8_t FreqCap_Init(uint32_t timer_hz)
{
    return FreqCap_InitEx(timer_hz, 1000000U);
}

uint8_t FreqCap_Read(uint32_t *out_hz_x10, uint16_t *out_duty_permille)
{
    uint16_t period_ticks;
    uint16_t high_ticks;
    uint32_t mask;

    mask = __get_PRIMASK();
    __disable_irq();
    if (fc_cap_ready == 0U)
    {
        if (fc_armed == 0U && (fc_tripped == 0U || (uint32_t)(Tick_GetMs() - fc_trip_ms) >= 20U))
        {
            freqcap_arm();
        }
        __set_PRIMASK(mask);
        return 0U;
    }
    period_ticks = fc_cap_period;
    high_ticks = fc_cap_high;
    freqcap_arm();
    __set_PRIMASK(mask);

    if (FreqCap_CalcEx(fc_tick_hz, period_ticks, high_ticks, out_hz_x10, out_duty_permille) != 0U)
    {
        fc_last_period_ticks = period_ticks;
        fc_last_high_ticks = high_ticks;
        fc_valid = 1U;
        return 1U;
    }
    return 0U;
}

uint8_t FreqCap_Poll(uint32_t now_ms, uint32_t timeout_ms, uint32_t *out_hz_x10, uint16_t *out_duty_permille)
{
    uint32_t hz10 = 0U;
    uint16_t duty = 0U;

    if (FreqCap_Read(&hz10, &duty) != 0U)
    {
        fc_last_ms = now_ms;
        fc_valid = 1U;
        if (out_hz_x10 != 0) *out_hz_x10 = hz10;
        if (out_duty_permille != 0) *out_duty_permille = duty;
        return 1U;
    }

    if (fc_valid != 0U && (uint32_t)(now_ms - fc_last_ms) > timeout_ms)
    {
        fc_valid = 0U;
        fc_last_period_ticks = 0U;
        fc_last_high_ticks = 0U;
        if (out_hz_x10 != 0) *out_hz_x10 = 0U;
        if (out_duty_permille != 0) *out_duty_permille = 0U;
    }
    return 0U;
}

uint32_t FreqCap_GetHighUs(void)
{
    if (fc_valid == 0U || fc_tick_hz == 0U || fc_last_high_ticks == 0U) return 0U;
    return (uint32_t)(((uint64_t)fc_last_high_ticks * 1000000U + (uint64_t)(fc_tick_hz / 2U)) / (uint64_t)fc_tick_hz);
}

uint32_t FreqCap_GetPeriodUs(void)
{
    if (fc_valid == 0U || fc_tick_hz == 0U || fc_last_period_ticks == 0U) return 0U;
    return (uint32_t)(((uint64_t)fc_last_period_ticks * 1000000U + (uint64_t)(fc_tick_hz / 2U)) / (uint64_t)fc_tick_hz);
}
#endif
