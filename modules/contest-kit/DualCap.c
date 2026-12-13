#include "DualCap.h"
#include "stm32f10x.h"
#include "Tick.h"

typedef struct {
    uint32_t stamp, period, ms;
    uint8_t seen;
} CapEdge;

static volatile CapEdge cap_a, cap_b;
static volatile uint32_t cap_base, cap_timeout;
static DualCapHook volatile cap_hook;

static void cap_edge(volatile CapEdge *e, uint32_t t, uint32_t now, uint32_t over)
{
    e->period = (e->seen && !over && now - e->ms < cap_timeout) ? t - e->stamp : 0U;
    e->stamp = t;
    e->ms = now;
    e->seen = 1U;
}

void DualCap_SetAHook(DualCapHook hook)
{
    cap_hook = hook;
}

uint8_t DualCap_Init(uint32_t timer_hz, uint32_t timeout_ms)
{
    GPIO_InitTypeDef gpio;
    uint32_t mask;
    if (!timer_hz || timer_hz % 1000000U || !timeout_ms || timeout_ms > 60000U) return 0U;
    mask = __get_PRIMASK();
    __disable_irq();
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);
    gpio.GPIO_Mode = GPIO_Mode_IPD;
    gpio.GPIO_Pin = GPIO_Pin_0 | GPIO_Pin_1;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOA, &gpio);
    TIM_DeInit(TIM2);
    cap_hook = 0;
    cap_base = 0U;
    cap_timeout = timeout_ms;
    cap_a.seen = cap_b.seen = 0U;
    cap_a.period = cap_b.period = 0U;
    TIM2->PSC = timer_hz / 1000000U - 1U;
    TIM2->ARR = 65535U;
    TIM2->CCMR1 = TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0;
    TIM2->CCER = TIM_CCER_CC1E | TIM_CCER_CC2E;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0U;
    TIM2->DIER = TIM_DIER_UIE | TIM_DIER_CC1IE | TIM_DIER_CC2IE;
    NVIC_ClearPendingIRQ(TIM2_IRQn);
    NVIC_SetPriority(TIM2_IRQn, 1U);
    NVIC_EnableIRQ(TIM2_IRQn);
    TIM2->CR1 = TIM_CR1_CEN;
    __set_PRIMASK(mask);
    return 1U;
}

/* A pending overflow belongs to captures at or below CNT. Service in <65 ms. */
void DualCap_IRQHandler(void)
{
    uint32_t sr, a, b, cnt, base, now;
    DualCapHook hook;
    if (!cap_timeout) return;
    sr = TIM2->SR;
    base = cap_base;
    a = (sr & TIM_SR_CC1IF) ? TIM2->CCR1 : 0U;
    b = (sr & TIM_SR_CC2IF) ? TIM2->CCR2 : 0U;
    cnt = TIM2->CNT;
    TIM2->SR = (uint16_t)~(sr & (TIM_SR_UIF | TIM_SR_CC1OF | TIM_SR_CC2OF));
    if (sr & TIM_SR_UIF) cap_base += 65536U;
    if (!(sr & (TIM_SR_CC1IF | TIM_SR_CC2IF))) return;
    now = Tick_GetMs();
    if (sr & TIM_SR_CC2IF)
        cap_edge(&cap_b, (b <= cnt ? cap_base : base) + b, now, sr & TIM_SR_CC2OF);
    if (sr & TIM_SR_CC1IF) {
        cap_edge(&cap_a, (a <= cnt ? cap_base : base) + a, now, sr & TIM_SR_CC1OF);
        hook = cap_hook;
        if (hook) hook();
    }
}

int16_t DualCap_WrapPhase(int32_t angle_x10)
{
    angle_x10 %= 3600;
    if (angle_x10 <= -1800) angle_x10 += 3600;
    if (angle_x10 > 1800) angle_x10 -= 3600;
    return (int16_t)angle_x10;
}

static uint32_t cap_hz10(uint32_t period)
{
    return period ? (10000000U + period / 2U) / period : 0U;
}

uint8_t DualCap_Read(DualCapResult *out)
{
    uint32_t mask, now, a, b, diff, mag, angle;
    int32_t dt;
    if (!out) return 0U;
    mask = __get_PRIMASK();
    __disable_irq();
    now = Tick_GetMs();
    if (now - cap_a.ms >= cap_timeout) cap_a.seen = 0U;
    if (now - cap_b.ms >= cap_timeout) cap_b.seen = 0U;
    a = cap_a.seen ? cap_a.period : 0U;
    b = cap_b.seen ? cap_b.period : 0U;
    diff = cap_b.stamp - cap_a.stamp;
    __set_PRIMASK(mask);
    out->a_period_us = a;
    out->b_period_us = b;
    out->a_lost = (a == 0U);
    out->b_lost = (b == 0U);
    out->a_hz_x10 = cap_hz10(a);
    out->b_hz_x10 = cap_hz10(b);
    out->dt_us = 0;
    out->P_x10 = 0;
    if (!a || !b) return 0U;
    dt = (diff <= 0x7FFFFFFFU) ? (int32_t)(diff % a) : -(int32_t)((0U - diff) % a);
    if (dt > (int32_t)(a / 2U)) dt -= (int32_t)a;
    if (dt < -(int32_t)((a - 1U) / 2U)) dt += (int32_t)a;
    mag = (uint32_t)(dt < 0 ? -dt : dt);
    angle = (uint32_t)(((uint64_t)mag * 3600U + a / 2U) / a);
    out->dt_us = dt;
    out->P_x10 = (int16_t)(dt < 0 ? -(int32_t)angle : (int32_t)angle);
    return 1U;
}
