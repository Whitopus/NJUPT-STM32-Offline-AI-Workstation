#include "Ultrasonic.h"
#ifndef HOST_TEST
#include "Delay.h"
#endif

#ifdef HOST_TEST
static volatile uint32_t host_dwt_cyccnt = 0U;
static uint32_t SystemCoreClock = 72000000U;
#define KIT_DWT_CYCCNT host_dwt_cyccnt
#else
#define KIT_DWT_CYCCNT (*(volatile uint32_t *)0xE0001004)
#endif

#define US_STATE_IDLE       0U
#define US_STATE_WAIT_ECHO  1U
#define US_STATE_MEASURING  2U
#define US_STATE_READY      3U

typedef struct {
    GPIO_TypeDef *trig_port;
    uint16_t trig_pin;
    GPIO_TypeDef *echo_port;
    uint16_t echo_pin;
    uint32_t last_poll_ms;
    uint8_t polled_once;
    volatile uint8_t state;
    volatile uint32_t rise_cyc;
    volatile uint32_t echo_cycles;
    uint32_t trig_ms;
    uint8_t async_started;
    uint8_t exti_en;
    uint32_t last_echo_ms;
    uint32_t last_valid_ms; /* Last accepted sample, not a rejected jump. */
    uint8_t reject_cnt;
    uint8_t has_valid;
    uint16_t med_buf[5];
    uint16_t last_out;
    uint16_t candidate_mm; /* Zero means no pending jump; valid echoes start at 20 mm. */
    uint8_t med_cnt;
} UltrasonicCh;

static UltrasonicCh us_ch[ULTRASONIC_MAX_CH];
static uint8_t us_dual_next_ch = 0U;
static uint32_t us_dual_last_trig_ms = 0U;
static uint8_t us_dual_started = 0U;

#ifndef HOST_TEST
static void enable_gpio_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

static uint8_t us_pin_to_idx(uint16_t pin, uint8_t *out_idx)
{
    uint8_t i;
    for (i = 0U; i < 16U; i++)
    {
        if (pin == (uint16_t)(1U << i))
        {
            *out_idx = i;
            return 1U;
        }
    }
    return 0U;
}

static IRQn_Type us_idx_to_irqn(uint8_t idx)
{
    if (idx == 0U) return EXTI0_IRQn;
    if (idx == 1U) return EXTI1_IRQn;
    if (idx == 2U) return EXTI2_IRQn;
    if (idx == 3U) return EXTI3_IRQn;
    if (idx == 4U) return EXTI4_IRQn;
    if (idx <= 9U) return EXTI9_5_IRQn;
    return EXTI15_10_IRQn;
}

void Ultrasonic_InitCh(uint8_t ch, GPIO_TypeDef *trig_port, uint16_t trig_pin,
                       GPIO_TypeDef *echo_port, uint16_t echo_pin)
{
    GPIO_InitTypeDef gpio;
    UltrasonicCh *u;
    uint32_t primask;
    if (ch >= ULTRASONIC_MAX_CH || trig_port == 0 || echo_port == 0) return;

    enable_gpio_clk(trig_port);
    enable_gpio_clk(echo_port);

    gpio.GPIO_Pin = trig_pin;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(trig_port, &gpio);
    GPIO_ResetBits(trig_port, trig_pin);

    gpio.GPIO_Pin = echo_pin;
    gpio.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(echo_port, &gpio);

    u = &us_ch[ch];
    if (u->exti_en != 0U)
    {
        primask = __get_PRIMASK();
        __disable_irq();
        EXTI->IMR &= ~(uint32_t)u->echo_pin;
        EXTI->PR = (uint32_t)u->echo_pin;
        u->exti_en = 0U;
        if (primask == 0U) __enable_irq();
    }
    u->trig_port = trig_port;
    u->trig_pin = trig_pin;
    u->echo_port = echo_port;
    u->echo_pin = echo_pin;
    u->last_poll_ms = 0U;
    u->polled_once = 0U;
    u->state = US_STATE_IDLE;
    u->async_started = 0U;
    u->exti_en = 0U;
    Ultrasonic_ResetFilterCh(ch);

    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    *(volatile uint32_t *)0xE0001000 |= 1U;
}

uint8_t Ultrasonic_EnableExtiCh(uint8_t ch)
{
    uint8_t pin_idx = 0U;
    uint32_t port_src = 0U;
    uint32_t shift;
    uint32_t primask;
    IRQn_Type irqn;
    UltrasonicCh *u;
    uint8_t other;

    if (ch >= ULTRASONIC_MAX_CH) return 0U;
    u = &us_ch[ch];
    if (u->echo_port == 0 || !us_pin_to_idx(u->echo_pin, &pin_idx)) return 0U;
    for (other = 0U; other < ULTRASONIC_MAX_CH; other++)
    {
        if (other != ch && us_ch[other].exti_en && us_ch[other].echo_pin == u->echo_pin)
        {
            return 0U;
        }
    }
    if (!u->exti_en && (EXTI->IMR & (uint32_t)u->echo_pin) != 0U)
    {
        return 0U;
    }
    if (u->echo_port == GPIOA) port_src = 0U;
    else if (u->echo_port == GPIOB) port_src = 1U;
    else if (u->echo_port == GPIOC) port_src = 2U;
    else return 0U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO, ENABLE);
    primask = __get_PRIMASK();
    __disable_irq();
    shift = (uint32_t)(pin_idx & 0x03U) * 4U;
    AFIO->EXTICR[pin_idx >> 2] = (AFIO->EXTICR[pin_idx >> 2] & ~(0x0FUL << shift)) | (port_src << shift);

    EXTI->RTSR |= (uint32_t)u->echo_pin;
    EXTI->FTSR |= (uint32_t)u->echo_pin;
    EXTI->IMR |= (uint32_t)u->echo_pin;

    irqn = us_idx_to_irqn(pin_idx);
    NVIC_SetPriority(irqn, NVIC_EncodePriority(NVIC_GetPriorityGrouping(), 1, 0));
    NVIC_EnableIRQ(irqn);
    u->state = US_STATE_IDLE;
    u->rise_cyc = 0U;
    u->echo_cycles = 0U;
    u->exti_en = 1U;
    EXTI->PR = (uint32_t)u->echo_pin;
    __set_PRIMASK(primask);
    return 1U;
}

void Ultrasonic_OnExtiIrq(void)
{
    uint8_t ch;
    uint8_t level;
    for (ch = 0U; ch < ULTRASONIC_MAX_CH; ch++)
    {
        UltrasonicCh *u = &us_ch[ch];
        if (!u->exti_en || u->echo_port == 0) continue;
        if ((EXTI->PR & (uint32_t)u->echo_pin) != 0U)
        {
            EXTI->PR = (uint32_t)u->echo_pin;
            level = (GPIO_ReadInputDataBit(u->echo_port, u->echo_pin) == Bit_SET) ? 1U : 0U;
            Ultrasonic_OnEchoEdgeCh(ch, level, KIT_DWT_CYCCNT);
        }
    }
}
#endif

void Ultrasonic_OnEchoEdgeCh(uint8_t ch, uint8_t rising, uint32_t cyc)
{
    UltrasonicCh *u;
    if (ch >= ULTRASONIC_MAX_CH) return;
    u = &us_ch[ch];
    if (rising)
    {
        if (u->state == US_STATE_WAIT_ECHO)
        {
            u->rise_cyc = cyc;
            u->state = US_STATE_MEASURING;
        }
    }
    else
    {
        if (u->state == US_STATE_MEASURING)
        {
            u->echo_cycles = (uint32_t)(cyc - u->rise_cyc);
            u->state = US_STATE_READY;
        }
    }
}

static void us_trigger_ch(UltrasonicCh *u, uint32_t now_ms)
{
#ifndef HOST_TEST
    uint32_t primask;
    if (u->trig_port == 0 || u->echo_port == 0) return;
    if (GPIO_ReadInputDataBit(u->echo_port, u->echo_pin) == Bit_SET) return;
    u->trig_ms = now_ms;
    u->async_started = 1U;
    primask = __get_PRIMASK();
    __disable_irq();
    EXTI->PR = (uint32_t)u->echo_pin;
    u->state = US_STATE_WAIT_ECHO;
    GPIO_SetBits(u->trig_port, u->trig_pin);
    __set_PRIMASK(primask);
    Delay_us(12U);
    GPIO_ResetBits(u->trig_port, u->trig_pin);
#else
    u->trig_ms = now_ms;
    u->async_started = 1U;
    u->state = US_STATE_WAIT_ECHO;
#endif
}

static void us_confirm(UltrasonicCh *u)
{
    u->last_valid_ms = u->last_echo_ms;
    u->has_valid = 1U;
}

static uint8_t us_decode_ready(UltrasonicCh *u, uint32_t now_ms, uint16_t *out_mm, uint8_t filtered)
{
    uint32_t cyc = u->echo_cycles;
    uint32_t cycles_per_us = SystemCoreClock / 1000000U;
    uint8_t ok;
    u->state = US_STATE_IDLE;
    if (cycles_per_us == 0U) cycles_per_us = 72U;
    ok = Ultrasonic_CyclesToMm(cyc, cycles_per_us, out_mm);
    if (ok)
    {
        u->last_echo_ms = now_ms;
        if (!filtered) us_confirm(u);
    }
    else u->candidate_mm = 0U;
    return ok;
}

static uint8_t us_poll_async(uint8_t ch, uint32_t now_ms, uint16_t *out_mm, uint8_t filtered)
{
    UltrasonicCh *u;
    if (ch >= ULTRASONIC_MAX_CH || out_mm == 0) return 0U;
    u = &us_ch[ch];

    if (u->state == US_STATE_READY)
    {
        return us_decode_ready(u, now_ms, out_mm, filtered);
    }
    if (u->state == US_STATE_WAIT_ECHO || u->state == US_STATE_MEASURING)
    {
        if ((uint32_t)(now_ms - u->trig_ms) >= 30U)
        {
#ifndef HOST_TEST
            uint32_t mask = __get_PRIMASK();
            __disable_irq();
            if (u->state == US_STATE_WAIT_ECHO || u->state == US_STATE_MEASURING)
            {
                u->state = US_STATE_IDLE;
            }
            __set_PRIMASK(mask);
#else
            u->state = US_STATE_IDLE;
#endif
            if (u->state == US_STATE_IDLE) u->candidate_mm = 0U;
        }
        return 0U;
    }
    if (u->async_started && (uint32_t)(now_ms - u->trig_ms) < 60U)
    {
        return 0U;
    }
    us_trigger_ch(u, now_ms);
    return 0U;
}

uint8_t Ultrasonic_PollAsyncMmCh(uint8_t ch, uint32_t now_ms, uint16_t *out_mm)
{
    return us_poll_async(ch, now_ms, out_mm, 0U);
}

static uint16_t us_distance(uint16_t a, uint16_t b)
{
    return (a > b) ? (uint16_t)(a - b) : (uint16_t)(b - a);
}

static uint16_t us_median5(const uint16_t *v)
{
    uint16_t sorted[5];
    uint8_t i, j;
    for (i = 0U; i < 5U; i++)
    {
        j = i;
        while (j > 0U && sorted[j - 1U] > v[i])
        {
            sorted[j] = sorted[j - 1U];
            j--;
        }
        sorted[j] = v[i];
    }
    return sorted[2];
}

static uint16_t us_filter(UltrasonicCh *u, uint16_t raw)
{
    uint8_t i;
    if (u->med_cnt >= 3U && us_distance(raw, u->last_out) > 180U)
    {
        /* Confirm a close pair or reacquire on the third rejected jump.
           A timeout cancels the pair, but cannot prolong the hold forever. */
        u->reject_cnt++;
        if (u->reject_cnt < 3U && (!u->candidate_mm || us_distance(raw, u->candidate_mm) > 80U))
        {
            u->candidate_mm = raw;
            return u->last_out;
        }
        for (i = 0U; i < 5U; i++) u->med_buf[i] = raw;
        u->med_cnt = 5U;
    }
    else
    {
        for (i = 1U; i < 5U; i++) u->med_buf[i - 1U] = u->med_buf[i];
        u->med_buf[4] = raw;
        if (u->med_cnt < 5U) u->med_cnt++;
    }
    u->candidate_mm = 0U;
    u->reject_cnt = 0U;
    us_confirm(u);
    if (u->med_cnt == 5U) u->last_out = us_median5(u->med_buf);
    else if (u->med_cnt >= 3U)
        u->last_out = Ultrasonic_Median3(u->med_buf[2], u->med_buf[3], u->med_buf[4]);
    else u->last_out = raw;
    return u->last_out;
}

uint8_t Ultrasonic_PollAsyncMedianMmCh(uint8_t ch, uint32_t now_ms, uint16_t *out_mm)
{
    UltrasonicCh *u;
    uint16_t raw = 0U;
    if (ch >= ULTRASONIC_MAX_CH || out_mm == 0) return 0U;
    if (!us_poll_async(ch, now_ms, &raw, 1U)) return 0U;

    u = &us_ch[ch];
    *out_mm = us_filter(u, raw);
    return 1U;
}

uint8_t Ultrasonic_PollDualAltMm(uint32_t now_ms, uint16_t gap_ms, uint8_t *out_ch, uint16_t *out_mm)
{
    uint8_t ch;
    if (out_ch == 0 || out_mm == 0) return 0U;
    if (gap_ms < 60U) gap_ms = 60U;

    for (ch = 0U; ch < ULTRASONIC_MAX_CH; ch++)
    {
        UltrasonicCh *u = &us_ch[ch];
        if (u->state == US_STATE_READY)
        {
            if (us_decode_ready(u, now_ms, out_mm, 0U))
            {
                *out_ch = ch;
                return 1U;
            }
            return 0U;
        }
        if (u->state == US_STATE_WAIT_ECHO || u->state == US_STATE_MEASURING)
        {
            if ((uint32_t)(now_ms - u->trig_ms) >= 30U)
            {
#ifndef HOST_TEST
                uint32_t mask = __get_PRIMASK();
                __disable_irq();
                if (u->state == US_STATE_WAIT_ECHO || u->state == US_STATE_MEASURING)
                {
                    u->state = US_STATE_IDLE;
                }
                __set_PRIMASK(mask);
#else
                u->state = US_STATE_IDLE;
#endif
            }
            return 0U;
        }
    }

    if (us_dual_started && (uint32_t)(now_ms - us_dual_last_trig_ms) < (uint32_t)gap_ms)
    {
        return 0U;
    }

    us_trigger_ch(&us_ch[us_dual_next_ch], now_ms);
    us_dual_last_trig_ms = now_ms;
    us_dual_started = 1U;
    us_dual_next_ch ^= 1U;
    return 0U;
}

uint8_t Ultrasonic_IsFreshCh(uint8_t ch, uint32_t now_ms, uint32_t timeout_ms)
{
    if (ch >= ULTRASONIC_MAX_CH || !us_ch[ch].has_valid) return 0U;
    return ((uint32_t)(now_ms - us_ch[ch].last_valid_ms) <= timeout_ms) ? 1U : 0U;
}

void Ultrasonic_ResetFilterCh(uint8_t ch)
{
    UltrasonicCh *u;
    if (ch >= ULTRASONIC_MAX_CH) return;
    u = &us_ch[ch];
    u->med_buf[0] = u->med_buf[1] = u->med_buf[2] = 0U;
    u->med_buf[3] = u->med_buf[4] = 0U;
    u->last_out = 0U;
    u->candidate_mm = 0U;
    u->med_cnt = 0U;
    u->has_valid = 0U;
    u->last_echo_ms = 0U;
    u->reject_cnt = 0U;
    u->last_valid_ms = 0U;
}

/* ---- 单路兼容包装 ---- */
#ifndef HOST_TEST
void Ultrasonic_Init(GPIO_TypeDef *trig_port, uint16_t trig_pin,
                     GPIO_TypeDef *echo_port, uint16_t echo_pin)
{
    Ultrasonic_InitCh(0U, trig_port, trig_pin, echo_port, echo_pin);
}

uint8_t Ultrasonic_EnableExti(void)
{
    return Ultrasonic_EnableExtiCh(0U);
}
#endif

void Ultrasonic_OnEchoEdge(uint8_t rising, uint32_t cyc)
{
    Ultrasonic_OnEchoEdgeCh(0U, rising, cyc);
}

uint8_t Ultrasonic_PollAsyncMm(uint32_t now_ms, uint16_t *out_mm)
{
    return Ultrasonic_PollAsyncMmCh(0U, now_ms, out_mm);
}

uint8_t Ultrasonic_PollAsyncMedianMm(uint32_t now_ms, uint16_t *out_mm)
{
    return Ultrasonic_PollAsyncMedianMmCh(0U, now_ms, out_mm);
}

uint8_t Ultrasonic_IsFresh(uint32_t now_ms, uint32_t timeout_ms)
{
    return Ultrasonic_IsFreshCh(0U, now_ms, timeout_ms);
}

void Ultrasonic_ResetFilter(void)
{
    Ultrasonic_ResetFilterCh(0U);
}

/* ---- 通用换算 ---- */
uint16_t Ultrasonic_UsToMm(uint32_t echo_us)
{
    uint32_t mm;
    if (echo_us >= 385506U) return 65535U;
    mm = (echo_us * 17U + 50U) / 100U;
    if (mm > 65535U) mm = 65535U;
    return (uint16_t)mm;
}

uint16_t Ultrasonic_UsToMmTemp(uint32_t echo_us, int8_t temp_c)
{
    int32_t t = (int32_t)temp_c;
    uint32_t v10;
    uint32_t mm;
    if (t < -40) t = -40;
    if (t > 85) t = 85;
    v10 = (uint32_t)(3314 + 6 * t);
    if (echo_us > 100000U) echo_us = 100000U;
    mm = (echo_us * v10 + 10000U) / 20000U;
    if (mm > 65535U) mm = 65535U;
    return (uint16_t)mm;
}

uint8_t Ultrasonic_CyclesToMm(uint32_t cycles, uint32_t cycles_per_us, uint16_t *out_mm)
{
    uint32_t us;
    if (out_mm == 0 || cycles_per_us == 0U) return 0U;
    us = (cycles + cycles_per_us / 2U) / cycles_per_us;
    if (us < 116U || us > 23500U) return 0U;
    *out_mm = Ultrasonic_UsToMm(us);
    return 1U;
}

uint16_t Ultrasonic_Median3(uint16_t a, uint16_t b, uint16_t c)
{
    if (a > b) { uint16_t t = a; a = b; b = t; }
    if (b > c) { uint16_t t = b; b = c; c = t; }
    if (a > b) { uint16_t t = a; a = b; b = t; }
    return b;
}

uint16_t Ultrasonic_MmToCmInt(uint16_t mm) { return (uint16_t)(mm / 10U); }
uint8_t Ultrasonic_MmToCmDec1(uint16_t mm) { return (uint8_t)(mm % 10U); }

uint8_t Ultrasonic_MmToPercent(uint16_t mm, uint16_t max_cm)
{
    uint32_t max_mm;
    uint32_t pct;
    if (max_cm == 0U) return 0U;
    max_mm = (uint32_t)max_cm * 10U;
    if (mm >= max_mm) return 100U;
    pct = ((uint32_t)mm * 100U + max_mm / 2U) / max_mm;
    if (pct > 100U) pct = 100U;
    return (uint8_t)pct;
}

#ifndef HOST_TEST
uint8_t Ultrasonic_MeasureMm(uint16_t *out_mm)
{
    uint32_t start_cyc;
    uint32_t rise_cyc;
    uint32_t cycles_per_us;
    uint32_t wait_limit;
    uint32_t echo_limit;
    UltrasonicCh *u = &us_ch[0];

    if (out_mm == 0 || u->trig_port == 0 || u->echo_port == 0) return 0U;
    if (GPIO_ReadInputDataBit(u->echo_port, u->echo_pin) == Bit_SET) return 0U;

    cycles_per_us = SystemCoreClock / 1000000U;
    if (cycles_per_us == 0U) cycles_per_us = 72U;
    wait_limit = 5000U * cycles_per_us;
    echo_limit = 25000U * cycles_per_us;

    GPIO_SetBits(u->trig_port, u->trig_pin);
    Delay_us(12U);
    GPIO_ResetBits(u->trig_port, u->trig_pin);

    start_cyc = KIT_DWT_CYCCNT;
    while (GPIO_ReadInputDataBit(u->echo_port, u->echo_pin) == Bit_RESET)
    {
        if ((uint32_t)(KIT_DWT_CYCCNT - start_cyc) >= wait_limit) return 0U;
    }

    rise_cyc = KIT_DWT_CYCCNT;
    while (GPIO_ReadInputDataBit(u->echo_port, u->echo_pin) == Bit_SET)
    {
        if ((uint32_t)(KIT_DWT_CYCCNT - rise_cyc) >= echo_limit) return 0U;
    }

    return Ultrasonic_CyclesToMm((uint32_t)(KIT_DWT_CYCCNT - rise_cyc), cycles_per_us, out_mm);
}

uint8_t Ultrasonic_PollMm(uint32_t now_ms, uint16_t *out_mm)
{
    uint8_t ok;
    UltrasonicCh *u = &us_ch[0];
    if (u->polled_once && (uint32_t)(now_ms - u->last_poll_ms) < 60U) return 0U;
    u->polled_once = 1U;
    u->last_poll_ms = now_ms;
    ok = Ultrasonic_MeasureMm(out_mm);
    if (ok)
    {
        u->last_echo_ms = now_ms;
        us_confirm(u);
    }
    return ok;
}
#endif
