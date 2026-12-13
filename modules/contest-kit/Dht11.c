#include "Dht11.h"
#include "Delay.h"

#ifdef HOST_TEST
static uint32_t host_primask = 0U;
#define KIT_GET_PRIMASK() host_primask
#define KIT_DISABLE_IRQ() ((void)0)
#define KIT_SET_PRIMASK(m) ((void)(m))
#else
#define KIT_GET_PRIMASK() __get_PRIMASK()
#define KIT_DISABLE_IRQ() __disable_irq()
#define KIT_SET_PRIMASK(m) __set_PRIMASK(m)
#endif

static GPIO_TypeDef *dht_port = 0;
static uint16_t dht_pin = 0U;
static uint32_t dht_last_ms = 0U;
static uint8_t dht_has_valid = 0U;
static uint8_t dht_cached_temp = 0U;
static uint8_t dht_cached_humi = 0U;
static uint8_t dht_polled_once = 0U;

static void dht_set_out(void)
{
    GPIO_InitTypeDef gpio;
    gpio.GPIO_Pin = dht_pin;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(dht_port, &gpio);
}

static void dht_set_in(void)
{
    GPIO_InitTypeDef gpio;
    gpio.GPIO_Pin = dht_pin;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(dht_port, &gpio);
}

void Dht11_Init(GPIO_TypeDef *port, uint16_t pin)
{
    if (port == 0) return;
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);

    dht_port = port;
    dht_pin = pin;
    dht_last_ms = 0U;
    dht_has_valid = 0U;
    dht_polled_once = 0U;
    dht_set_out();
    GPIO_SetBits(dht_port, dht_pin);
}

uint8_t Dht11_ParsePacket(const uint8_t buf[5], uint8_t *out_temp, uint8_t *out_humi)
{
    uint8_t sum;
    if (buf == 0 || out_temp == 0 || out_humi == 0) return 0U;
    sum = (uint8_t)(buf[0] + buf[1] + buf[2] + buf[3]);
    if (sum != buf[4]) return 0U;
    *out_humi = buf[0];
    *out_temp = buf[2];
    return 1U;
}

static uint8_t dht_wait_level(BitAction level, uint16_t timeout_us)
{
    uint16_t t = 0U;
    while (GPIO_ReadInputDataBit(dht_port, dht_pin) != level)
    {
        Delay_us(2U);
        t += 2U;
        if (t >= timeout_us) return 0U;
    }
    return 1U;
}

uint8_t Dht11_Read(uint8_t *out_temp, uint8_t *out_humi)
{
    uint8_t buf[5];
    uint8_t i, j;
    uint32_t primask;

    if (dht_port == 0 || out_temp == 0 || out_humi == 0) return 0U;

    dht_set_out();
    GPIO_ResetBits(dht_port, dht_pin);
    Delay_ms(20U);

    primask = KIT_GET_PRIMASK();
    KIT_DISABLE_IRQ();
    dht_set_in();
    Delay_us(30U);

    if (!dht_wait_level(Bit_RESET, 100U) ||
        !dht_wait_level(Bit_SET, 120U) ||
        !dht_wait_level(Bit_RESET, 120U))
    {
        KIT_SET_PRIMASK(primask);
        return 0U;
    }

    for (i = 0U; i < 5U; i++)
    {
        buf[i] = 0U;
        for (j = 0U; j < 8U; j++)
        {
            if (!dht_wait_level(Bit_SET, 100U)) { KIT_SET_PRIMASK(primask); return 0U; }
            Delay_us(40U);
            buf[i] <<= 1;
            if (GPIO_ReadInputDataBit(dht_port, dht_pin) == Bit_SET) buf[i] |= 1U;
            if (!dht_wait_level(Bit_RESET, 100U)) { KIT_SET_PRIMASK(primask); return 0U; }
        }
    }
    KIT_SET_PRIMASK(primask);
    return Dht11_ParsePacket(buf, out_temp, out_humi);
}

uint8_t Dht11_Poll(uint32_t now_ms, uint16_t interval_ms, uint8_t *out_temp, uint8_t *out_humi)
{
    uint8_t t, h;
    if (out_temp == 0 || out_humi == 0) return 0U;
    if (interval_ms < 1000U) interval_ms = 1000U;

    if (!dht_polled_once || (uint32_t)(now_ms - dht_last_ms) >= (uint32_t)interval_ms)
    {
        dht_polled_once = 1U;
        dht_last_ms = now_ms;
        if (Dht11_Read(&t, &h))
        {
            dht_cached_temp = t;
            dht_cached_humi = h;
            dht_has_valid = 1U;
        }
    }
    if (!dht_has_valid) return 0U;
    *out_temp = dht_cached_temp;
    *out_humi = dht_cached_humi;
    return 1U;
}
