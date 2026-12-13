#include "Encoder.h"

#ifdef HOST_TEST
#define ENC_GET_PRIMASK() 0U
#define ENC_DISABLE_IRQ() ((void)0)
#define ENC_SET_PRIMASK(m) ((void)(m))
#else
#define ENC_GET_PRIMASK() __get_PRIMASK()
#define ENC_DISABLE_IRQ() __disable_irq()
#define ENC_SET_PRIMASK(m) __set_PRIMASK(m)
#endif

static GPIO_TypeDef *enc_port_a = 0;
static GPIO_TypeDef *enc_port_b = 0;
static uint16_t enc_pin_a = 0U;
static uint16_t enc_pin_b = 0U;
static uint8_t enc_prev_ab = 3U;
static int8_t enc_accum = 0;
static uint8_t enc_steps_per_detent = 4U;
static uint8_t enc_exti_en = 0U;
static volatile int16_t enc_irq_delta = 0;

/* 16 态正交格雷码转移查表：非法跳变（弹跳毛刺）直接记 0 */
static const int8_t enc_lut[16] = {
    0, -1,  1,  0,
    1,  0,  0, -1,
   -1,  0,  0,  1,
    0,  1, -1,  0
};

static void enc_enable_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

void Encoder_Init(GPIO_TypeDef *port_a, uint16_t pin_a,
                  GPIO_TypeDef *port_b, uint16_t pin_b)
{
    GPIO_InitTypeDef gpio;
    uint8_t a, b;
    if (port_a == 0 || port_b == 0) return;

#ifndef HOST_TEST
    if (enc_exti_en != 0U)
    {
        uint32_t mask = __get_PRIMASK();
        uint32_t old_pins = (uint32_t)enc_pin_a | (uint32_t)enc_pin_b;
        __disable_irq();
        EXTI->IMR &= ~old_pins;
        EXTI->PR = old_pins;
        enc_exti_en = 0U;
        __set_PRIMASK(mask);
    }
#endif

    enc_enable_clk(port_a);
    enc_enable_clk(port_b);

    gpio.GPIO_Mode = GPIO_Mode_IPU;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    gpio.GPIO_Pin = pin_a;
    GPIO_Init(port_a, &gpio);
    gpio.GPIO_Pin = pin_b;
    GPIO_Init(port_b, &gpio);

    enc_port_a = port_a;
    enc_pin_a = pin_a;
    enc_port_b = port_b;
    enc_pin_b = pin_b;
    a = (GPIO_ReadInputDataBit(enc_port_a, enc_pin_a) == Bit_SET) ? 1U : 0U;
    b = (GPIO_ReadInputDataBit(enc_port_b, enc_pin_b) == Bit_SET) ? 1U : 0U;
    Encoder_ResetState(a, b);
}

void Encoder_SetStepsPerDetent(uint8_t steps)
{
    if (steps == 1U || steps == 2U || steps == 4U)
    {
        enc_steps_per_detent = steps;
        enc_accum = 0;
    }
}

void Encoder_ResetState(uint8_t a, uint8_t b)
{
    enc_prev_ab = (uint8_t)(((a ? 1U : 0U) << 1) | (b ? 1U : 0U));
    enc_accum = 0;
}

int8_t Encoder_Step(uint8_t a, uint8_t b)
{
    uint8_t cur_ab = (uint8_t)(((a ? 1U : 0U) << 1) | (b ? 1U : 0U));
    int8_t step = enc_lut[(enc_prev_ab << 2) | cur_ab];
    enc_prev_ab = cur_ab;

    if (step == 0) return 0;
    enc_accum += step;
    if (enc_accum >= (int8_t)enc_steps_per_detent)
    {
        enc_accum = 0;
        return 1;
    }
    if (enc_accum <= -(int8_t)enc_steps_per_detent)
    {
        enc_accum = 0;
        return -1;
    }
    return 0;
}

int8_t Encoder_PollDelta(void)
{
    uint8_t a, b;
    if (enc_port_a == 0 || enc_port_b == 0) return 0;
    a = (GPIO_ReadInputDataBit(enc_port_a, enc_pin_a) == Bit_SET) ? 1U : 0U;
    b = (GPIO_ReadInputDataBit(enc_port_b, enc_pin_b) == Bit_SET) ? 1U : 0U;
    return Encoder_Step(a, b);
}

int32_t Encoder_ApplyDelta(int32_t cur, int8_t delta, int32_t step, int32_t min_v, int32_t max_v)
{
    int64_t next = (int64_t)cur + (int64_t)delta * (int64_t)step;
    if (next < (int64_t)min_v) next = (int64_t)min_v;
    if (next > (int64_t)max_v) next = (int64_t)max_v;
    return (int32_t)next;
}

#ifndef HOST_TEST
static uint8_t enc_pin_to_idx(uint16_t pin, uint8_t *out_idx)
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

static uint8_t enc_port_to_src(GPIO_TypeDef *port, uint32_t *out_src)
{
    if (port == GPIOA) { *out_src = 0U; return 1U; }
    if (port == GPIOB) { *out_src = 1U; return 1U; }
    if (port == GPIOC) { *out_src = 2U; return 1U; }
    return 0U;
}

static IRQn_Type enc_idx_to_irqn(uint8_t idx)
{
    if (idx == 0U) return EXTI0_IRQn;
    if (idx == 1U) return EXTI1_IRQn;
    if (idx == 2U) return EXTI2_IRQn;
    if (idx == 3U) return EXTI3_IRQn;
    if (idx == 4U) return EXTI4_IRQn;
    if (idx <= 9U) return EXTI9_5_IRQn;
    return EXTI15_10_IRQn;
}

static void enc_config_exti_pin(uint8_t idx, uint32_t port_src, uint16_t pin)
{
    uint32_t shift = (uint32_t)(idx & 0x03U) * 4U;
    IRQn_Type irqn = enc_idx_to_irqn(idx);
    uint32_t group = (idx >= 10U) ? 0xFC00U : (idx >= 5U) ? 0x03E0U : (uint32_t)pin;

    AFIO->EXTICR[idx >> 2] = (AFIO->EXTICR[idx >> 2] & ~(0x0FUL << shift)) | (port_src << shift);
    EXTI->RTSR |= (uint32_t)pin;
    EXTI->FTSR |= (uint32_t)pin;
    /* Only assign the default on an unused vector in its reset state. */
    if ((EXTI->IMR & group) == 0U &&
        (NVIC->ISER[(uint32_t)irqn >> 5] & (1UL << ((uint32_t)irqn & 31U))) == 0U &&
        NVIC_GetPriority(irqn) == 0U)
    {
        NVIC_SetPriority(irqn, 0x0FU);
    }
    EXTI->IMR |= (uint32_t)pin;
    NVIC_EnableIRQ(irqn);
}

uint8_t Encoder_EnableExti(void)
{
    uint8_t idx_a = 0U, idx_b = 0U;
    uint32_t src_a = 0U, src_b = 0U;
    uint32_t primask;

    if (enc_port_a == 0 || enc_port_b == 0) return 0U;
    if (!enc_pin_to_idx(enc_pin_a, &idx_a) || !enc_pin_to_idx(enc_pin_b, &idx_b)) return 0U;
    if (idx_a == idx_b) return 0U;
    if (!enc_port_to_src(enc_port_a, &src_a) || !enc_port_to_src(enc_port_b, &src_b)) return 0U;
    if ((EXTI->IMR & ((uint32_t)enc_pin_a | (uint32_t)enc_pin_b)) != 0U) return 0U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO, ENABLE);
    primask = __get_PRIMASK();
    __disable_irq();
    enc_config_exti_pin(idx_a, src_a, enc_pin_a);
    enc_config_exti_pin(idx_b, src_b, enc_pin_b);
    enc_irq_delta = 0;
    enc_accum = 0;
    enc_exti_en = 1U;
    EXTI->PR = (uint32_t)enc_pin_a | (uint32_t)enc_pin_b;
    __set_PRIMASK(primask);
    return 1U;
}

void Encoder_OnExtiIrq(void)
{
    uint32_t mask;
    uint8_t a, b;
    int8_t d;
    int32_t next;

    if (!enc_exti_en || enc_port_a == 0 || enc_port_b == 0) return;
    mask = (uint32_t)enc_pin_a | (uint32_t)enc_pin_b;
    if ((EXTI->PR & mask) != 0U)
    {
        EXTI->PR = (EXTI->PR & mask);
        a = (GPIO_ReadInputDataBit(enc_port_a, enc_pin_a) == Bit_SET) ? 1U : 0U;
        b = (GPIO_ReadInputDataBit(enc_port_b, enc_pin_b) == Bit_SET) ? 1U : 0U;
        d = Encoder_Step(a, b);
        if (d != 0)
        {
            next = (int32_t)enc_irq_delta + (int32_t)d;
            if (next > 32000) next = 32000;
            if (next < -32000) next = -32000;
            enc_irq_delta = (int16_t)next;
        }
    }
}
#endif

int16_t Encoder_TakeIrqDelta(void)
{
    uint32_t primask = ENC_GET_PRIMASK();
    int16_t val;
    ENC_DISABLE_IRQ();
    val = enc_irq_delta;
    enc_irq_delta = 0;
    ENC_SET_PRIMASK(primask);
    return val;
}
