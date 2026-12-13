#include "Key.h"

typedef struct {
    GPIO_TypeDef *port;
    uint16_t pin;
    uint8_t enabled;
    uint8_t wait_release;
    uint8_t stable;
    uint8_t previous;
    uint8_t long_reported;
    uint32_t changed_ms;
    uint32_t press_ms;
    uint32_t repeat_ms;
} KeyState;

static KeyState key_channels[KEY_MAX_CHANNELS];

#ifdef HOST_TEST
static uint8_t key_host_raw[KEY_MAX_CHANNELS];

void Key_TestSetRaw(uint8_t ch, uint8_t pressed)
{
    if (ch < KEY_MAX_CHANNELS) key_host_raw[ch] = pressed ? 1U : 0U;
}

void Key_TestResetAll(void)
{
    uint8_t i;
    for (i = 0U; i < KEY_MAX_CHANNELS; i++)
    {
        key_host_raw[i] = 0U;
        key_channels[i].enabled = 0U;
        key_channels[i].wait_release = 0U;
        key_channels[i].stable = 0U;
        key_channels[i].previous = 0U;
        key_channels[i].long_reported = 0U;
        key_channels[i].changed_ms = 0U;
        key_channels[i].press_ms = 0U;
        key_channels[i].repeat_ms = 0U;
    }
}
#endif

static uint8_t key_read_raw(uint8_t ch, const KeyState *k)
{
#ifdef HOST_TEST
    (void)k;
    return (ch < KEY_MAX_CHANNELS && key_host_raw[ch]) ? 1U : 0U;
#else
    (void)ch;
    return (GPIO_ReadInputDataBit(k->port, k->pin) == Bit_RESET) ? 1U : 0U;
#endif
}

void Key_InitChannel(uint8_t ch, GPIO_TypeDef *port, uint16_t pin)
{
#ifndef HOST_TEST
    GPIO_InitTypeDef gpio;
#endif
    uint8_t init_raw;
    if (ch >= KEY_MAX_CHANNELS || port == 0) return;

#ifndef HOST_TEST
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);

    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);
#endif

    key_channels[ch].port = port;
    key_channels[ch].pin = pin;
    init_raw = key_read_raw(ch, &key_channels[ch]);
    key_channels[ch].enabled = 1U;
    key_channels[ch].wait_release = init_raw;
    key_channels[ch].stable = 0U;
    key_channels[ch].previous = init_raw;
    key_channels[ch].long_reported = 0U;
    key_channels[ch].changed_ms = 0U;
    key_channels[ch].press_ms = 0U;
    key_channels[ch].repeat_ms = 0U;
}

static uint8_t key_update_debounce(uint8_t ch, KeyState *k, uint32_t now_ms, uint8_t *out_edge_down, uint8_t *out_edge_up)
{
    uint8_t raw = key_read_raw(ch, k);
    *out_edge_down = 0U;
    *out_edge_up = 0U;

    if (k->wait_release)
    {
        if (raw == 0U)
        {
            k->wait_release = 0U;
            k->previous = 0U;
            k->stable = 0U;
        }
        return 0U;
    }

    if (raw != k->previous)
    {
        k->previous = raw;
        k->changed_ms = now_ms;
    }
    if (raw != k->stable && (uint32_t)(now_ms - k->changed_ms) >= 20U)
    {
        k->stable = raw;
        if (k->stable) *out_edge_down = 1U;
        else *out_edge_up = 1U;
    }
    return k->stable;
}

uint8_t Key_PollPressed(uint8_t ch, uint32_t now_ms)
{
    uint8_t down = 0U, up = 0U;
    if (ch >= KEY_MAX_CHANNELS || !key_channels[ch].enabled) return 0U;
    key_update_debounce(ch, &key_channels[ch], now_ms, &down, &up);
    return down;
}

uint8_t Key_PollEvent(uint8_t ch, uint32_t now_ms, uint16_t long_ms)
{
    KeyState *k;
    uint8_t down = 0U, up = 0U, st;
    if (ch >= KEY_MAX_CHANNELS || !key_channels[ch].enabled) return KEY_EVT_NONE;
    if (long_ms == 0U) long_ms = 1500U;

    k = &key_channels[ch];
    st = key_update_debounce(ch, k, now_ms, &down, &up);
    if (down)
    {
        k->press_ms = now_ms;
        k->long_reported = 0U;
    }
    if (up)
    {
        if (!k->long_reported) return KEY_EVT_SHORT;
        k->long_reported = 0U;
        return KEY_EVT_NONE;
    }
    if (st && !k->long_reported && (uint32_t)(now_ms - k->press_ms) >= (uint32_t)long_ms)
    {
        k->long_reported = 1U;
        return KEY_EVT_LONG;
    }
    return KEY_EVT_NONE;
}

uint8_t Key_PollRepeat(uint8_t ch, uint32_t now_ms, uint16_t hold_ms, uint16_t repeat_ms)
{
    KeyState *k;
    uint8_t down = 0U, up = 0U, st;
    if (ch >= KEY_MAX_CHANNELS || !key_channels[ch].enabled) return 0U;
    if (hold_ms == 0U) hold_ms = 500U;
    if (repeat_ms == 0U) repeat_ms = 120U;

    k = &key_channels[ch];
    st = key_update_debounce(ch, k, now_ms, &down, &up);
    if (down)
    {
        k->press_ms = now_ms;
        k->repeat_ms = now_ms;
        return 1U;
    }
    if (st && (uint32_t)(now_ms - k->press_ms) >= (uint32_t)hold_ms &&
        (uint32_t)(now_ms - k->repeat_ms) >= (uint32_t)repeat_ms)
    {
        k->repeat_ms = now_ms;
        return 1U;
    }
    return 0U;
}

uint8_t Key_IsDown(uint8_t ch)
{
    if (ch >= KEY_MAX_CHANNELS || !key_channels[ch].enabled) return 0U;
    return key_channels[ch].stable;
}
