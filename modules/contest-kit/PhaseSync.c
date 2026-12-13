#include "PhaseSync.h"
#ifndef HOST_TEST
#include "Tick.h"
#endif

uint8_t PhaseSync_CalcSchedule(uint16_t period_us, uint8_t mult, uint16_t phase_deg,
                               uint8_t *out_start_high, uint16_t out_toggles[4], uint8_t *out_count)
{
    if (period_us < 800U || period_us > 52000U || out_start_high == 0 || out_toggles == 0 || out_count == 0)
    {
        return 0U;
    }
    if (mult != 2U) mult = 1U;
    if (phase_deg != 90U && phase_deg != 180U) phase_deg = 0U;

    if (mult == 1U)
    {
        if (phase_deg == 0U)
        {
            *out_start_high = 1U;
            out_toggles[0] = (uint16_t)(period_us / 2U);
            *out_count = 1U;
        }
        else if (phase_deg == 180U)
        {
            *out_start_high = 0U;
            out_toggles[0] = (uint16_t)(period_us / 2U);
            *out_count = 1U;
        }
        else
        {
            *out_start_high = 0U;
            out_toggles[0] = (uint16_t)(period_us / 4U);
            out_toggles[1] = (uint16_t)((period_us * 3U) / 4U);
            *out_count = 2U;
        }
    }
    else
    {
        if (phase_deg == 90U)
        {
            *out_start_high = 0U;
            out_toggles[0] = (uint16_t)(period_us / 8U);
            out_toggles[1] = (uint16_t)((period_us * 3U) / 8U);
            out_toggles[2] = (uint16_t)((period_us * 5U) / 8U);
            out_toggles[3] = (uint16_t)((period_us * 7U) / 8U);
            *out_count = 4U;
        }
        else
        {
            *out_start_high = (phase_deg == 0U) ? 1U : 0U;
            out_toggles[0] = (uint16_t)(period_us / 4U);
            out_toggles[1] = (uint16_t)(period_us / 2U);
            out_toggles[2] = (uint16_t)((period_us * 3U) / 4U);
            *out_count = 3U;
        }
    }
    return 1U;
}

#ifndef HOST_TEST
static volatile uint32_t last_edge;
static volatile uint8_t have_edge;
static volatile uint8_t locked;
static volatile uint8_t enabled;
static uint8_t ready;
static uint16_t previous;
static volatile uint16_t last_period_us = 10000U;
static volatile uint8_t sync_mult = 1U;
static volatile uint16_t sync_phase = 0U;

static volatile uint16_t sched_toggles[4];
static volatile uint8_t sched_count = 0U;
static volatile uint8_t sched_idx = 0U;
static void (*cc_hook)(void) = 0;

static uint16_t Sync_CheckStable(uint16_t period, uint16_t *prior)
{
    uint16_t old = *prior;
    uint16_t difference = (old > period) ? (uint16_t)(old - period) : (uint16_t)(period - old);
    *prior = (period >= 800U && period <= 52000U) ? period : 0U;
    return (*prior && old && difference <= (uint16_t)(old / 8U + 4U)) ? period : 0U;
}

static void phase_set_oc4_mode(uint16_t oc_mode)
{
    uint16_t ccmr2 = TIM1->CCMR2;
    ccmr2 &= (uint16_t)(~(uint16_t)TIM_CCMR2_OC4M);
    ccmr2 |= (uint16_t)(oc_mode << 8);
    TIM1->CCMR2 = ccmr2;
}

void PhaseSync_SetMode(uint8_t mult_1_or_2, uint16_t phase_deg_0_90_180)
{
    uint32_t mask = __get_PRIMASK();
    uint8_t m = (mult_1_or_2 == 2U) ? 2U : 1U;
    uint16_t ph = (phase_deg_0_90_180 == 90U || phase_deg_0_90_180 == 180U) ? phase_deg_0_90_180 : 0U;
    __disable_irq();
    sync_mult = m;
    sync_phase = ph;
    __set_PRIMASK(mask);
}

void PhaseSync_SetCcHook(void (*hook)(void))
{
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    cc_hook = hook;
    __set_PRIMASK(mask);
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
    PhaseSync_SetCcHook(0);
    rate = clocks.PCLK2_Frequency;
    if (rate != clocks.HCLK_Frequency) rate *= 2U;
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
    base.TIM_Prescaler = (uint16_t)(rate / 1000000U - 1U);
    base.TIM_Period = 65535U;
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
    irq.NVIC_IRQChannelPreemptionPriority = 0U;
    irq.NVIC_IRQChannelSubPriority = 0U;
    irq.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&irq);

    TIM_ClearFlag(TIM1, TIM_FLAG_CC1 | TIM_FLAG_CC1OF | TIM_FLAG_CC4);
    TIM_ITConfig(TIM1, TIM_IT_CC1, ENABLE);
    TIM_Cmd(TIM1, ENABLE);
    locked = 0U;
    have_edge = 0U;
    previous = 0U;
    ready = 1U;
}

static uint32_t sync_timeout_ms(void)
{
    return locked ? (uint32_t)(last_period_us / 500U) + 16U : 65U;
}

void PhaseSync_Service(uint8_t active)
{
    uint32_t mask;
    uint32_t timeout_ms;
    if (!ready) return;
    mask = __get_PRIMASK();
    __disable_irq();
    timeout_ms = sync_timeout_ms();
    if (!active || !enabled || (have_edge && (uint32_t)(Tick_GetMs() - last_edge) >= timeout_ms))
    {
        TIM_ITConfig(TIM1, TIM_IT_CC4, DISABLE);
        TIM_CtrlPWMOutputs(TIM1, DISABLE);
        previous = 0U;
        have_edge = 0U;
        locked = 0U;
        sched_count = 0U;
    }
    enabled = active;
    __set_PRIMASK(mask);
}

void TIM1_CC_IRQHandler(void)
{
    if (cc_hook != 0)
    {
        cc_hook();
        return;
    }
    if (TIM_GetITStatus(TIM1, TIM_IT_CC4) != RESET)
    {
        TIM_ClearITPendingBit(TIM1, TIM_IT_CC4);
        if (enabled && sched_idx < sched_count)
        {
            TIM_SetCompare4(TIM1, sched_toggles[sched_idx]);
            sched_idx++;
        }
        else
        {
            TIM_ITConfig(TIM1, TIM_IT_CC4, DISABLE);
        }
    }

    if (TIM_GetITStatus(TIM1, TIM_IT_CC1) != RESET)
    {
        uint16_t period;
        uint16_t stable_p = 0U;
        uint8_t overcapture;
        uint32_t timeout_ms = sync_timeout_ms();

        overcapture = (TIM_GetFlagStatus(TIM1, TIM_FLAG_CC1OF) != RESET) ? 1U : 0U;
        period = TIM_GetCapture1(TIM1);
        if (overcapture) TIM_ClearFlag(TIM1, TIM_FLAG_CC1OF);
        if (!enabled) return;

        if (have_edge && !overcapture && (uint32_t)(Tick_GetMs() - last_edge) < timeout_ms)
        {
            stable_p = Sync_CheckStable(period, &previous);
        }
        else
        {
            previous = 0U;
        }
        last_edge = Tick_GetMs();
        have_edge = 1U;

        if (stable_p != 0U)
        {
            uint8_t start_high = 1U;
            uint16_t toggles[4];
            uint8_t cnt = 0U;
            last_period_us = stable_p;
            locked = 1U;
            if (PhaseSync_CalcSchedule(stable_p, sync_mult, sync_phase, &start_high, toggles, &cnt))
            {
                if (cnt == 1U)
                {
                    TIM_ITConfig(TIM1, TIM_IT_CC4, DISABLE);
                    sched_count = 0U;
                    phase_set_oc4_mode(start_high ? TIM_OCMode_PWM1 : TIM_OCMode_PWM2);
                    TIM_SetCompare4(TIM1, toggles[0]);
                    TIM_CtrlPWMOutputs(TIM1, ENABLE);
                }
                else
                {
                    uint8_t i;
                    for (i = 0U; i < cnt; i++) sched_toggles[i] = toggles[i];
                    sched_count = cnt;
                    sched_idx = 1U;
                    TIM_ForcedOC4Config(TIM1, start_high ? TIM_ForcedAction_Active : TIM_ForcedAction_InActive);
                    phase_set_oc4_mode(TIM_OCMode_Toggle);
                    TIM_SetCompare4(TIM1, toggles[0]);
                    TIM_ClearITPendingBit(TIM1, TIM_IT_CC4);
                    TIM_ITConfig(TIM1, TIM_IT_CC4, ENABLE);
                    TIM_CtrlPWMOutputs(TIM1, ENABLE);
                }
                return;
            }
        }
        locked = 0U;
        TIM_ITConfig(TIM1, TIM_IT_CC4, DISABLE);
        TIM_CtrlPWMOutputs(TIM1, DISABLE);
    }
}
#endif
