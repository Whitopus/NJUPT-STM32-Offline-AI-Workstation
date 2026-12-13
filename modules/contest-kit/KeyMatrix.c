#include "KeyMatrix.h"
#ifndef HOST_TEST
#include "Delay.h"
#endif
#include <string.h>

static KeyMatrixPin km_rows[4];
static KeyMatrixPin km_cols[4];
static char km_map[16] = {
    '1','2','3','A',
    '4','5','6','B',
    '7','8','9','C',
    '*','0','#','D'
};

static uint8_t km_prev_raw = 0U;
static uint8_t km_stable_key = 0U;
static uint32_t km_changed_ms = 0U;
static uint8_t km_wait_release = 0U;
static uint32_t km_last_scan_ms = 0U;
static uint8_t km_scan_inited = 0U;

#ifndef HOST_TEST
static void km_enable_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

void KeyMatrix_SetRowPin(uint8_t row_0_to_3, GPIO_TypeDef *port, uint16_t pin)
{
    GPIO_InitTypeDef gpio;
    if (row_0_to_3 >= 4U || port == 0) return;

    km_enable_clk(port);
    GPIO_SetBits(port, pin);
    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_Out_OD;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);

    km_rows[row_0_to_3].port = port;
    km_rows[row_0_to_3].pin = pin;
    km_prev_raw = 0U;
    km_stable_key = 0U;
    km_changed_ms = 0U;
    km_wait_release = 0U;
    km_scan_inited = 0U;
}

void KeyMatrix_SetColPin(uint8_t col_0_to_3, GPIO_TypeDef *port, uint16_t pin)
{
    GPIO_InitTypeDef gpio;
    if (col_0_to_3 >= 4U || port == 0) return;

    km_enable_clk(port);
    gpio.GPIO_Pin = pin;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(port, &gpio);

    km_cols[col_0_to_3].port = port;
    km_cols[col_0_to_3].pin = pin;
    km_prev_raw = 0U;
    km_stable_key = 0U;
    km_changed_ms = 0U;
    km_wait_release = 0U;
    km_scan_inited = 0U;
}

static uint8_t km_scan_raw(void);

void KeyMatrix_Init(const KeyMatrixPin rows[4], const KeyMatrixPin cols[4])
{
    uint8_t i;
    uint8_t init_raw;
    if (rows == 0 || cols == 0) return;

    for (i = 0U; i < 4U; i++)
    {
        KeyMatrix_SetRowPin(i, rows[i].port, rows[i].pin);
        KeyMatrix_SetColPin(i, cols[i].port, cols[i].pin);
    }

    init_raw = km_scan_raw();
    km_prev_raw = init_raw;
    km_stable_key = 0U;
    km_changed_ms = 0U;
    km_wait_release = (init_raw != 0U) ? 1U : 0U;
    km_last_scan_ms = 0U;
    km_scan_inited = 0U;
}

static uint8_t km_scan_raw(void)
{
    uint8_t r;
    uint8_t c;
    uint8_t found = 0U;
    uint8_t count = 0U;

    for (r = 0U; r < 4U; r++)
    {
        if (km_rows[r].port == 0) return 0U;
        GPIO_SetBits(km_rows[r].port, km_rows[r].pin);
    }
    Delay_us(20U);

    for (r = 0U; r < 4U; r++)
    {
        GPIO_ResetBits(km_rows[r].port, km_rows[r].pin);
        Delay_us(15U);
        for (c = 0U; c < 4U; c++)
        {
            if (km_cols[c].port != 0 && GPIO_ReadInputDataBit(km_cols[c].port, km_cols[c].pin) == Bit_RESET)
            {
                found = (uint8_t)(r * 4U + c + 1U);
                count++;
            }
        }
        GPIO_SetBits(km_rows[r].port, km_rows[r].pin);
        Delay_us(20U);
    }

    return (count == 1U) ? found : ((count > 1U) ? 0xFFU : 0U);
}

uint8_t KeyMatrix_ScanRaw(void)
{
    uint8_t raw = km_scan_raw();
    return (raw == 0xFFU) ? 0U : raw;
}
#endif

void KeyMatrix_SetKeyMap(const char map[16])
{
    if (map == 0) return;
    memcpy(km_map, map, 16U);
}

char KeyMatrix_KeyToChar(uint8_t key_1_to_16)
{
    if (key_1_to_16 < 1U || key_1_to_16 > 16U) return '\0';
    return km_map[key_1_to_16 - 1U];
}

uint8_t KeyMatrix_FeedRaw(uint8_t raw_key, uint32_t now_ms)
{
    if (raw_key == 0xFFU)
    {
        km_wait_release = 1U;
        km_stable_key = 0U;
        return 0U;
    }
    if (km_wait_release)
    {
        if (raw_key == 0U)
        {
            km_wait_release = 0U;
            km_prev_raw = 0U;
            km_stable_key = 0U;
        }
        return 0U;
    }

    if (raw_key != km_prev_raw)
    {
        km_prev_raw = raw_key;
        km_changed_ms = now_ms;
    }

    if (raw_key != km_stable_key && (uint32_t)(now_ms - km_changed_ms) >= 20U)
    {
        uint8_t prev_stable = km_stable_key;
        km_stable_key = raw_key;
        if (km_stable_key != 0U && km_stable_key != prev_stable)
        {
            return km_stable_key;
        }
    }
    return 0U;
}

#ifndef HOST_TEST
uint8_t KeyMatrix_PollKey(uint32_t now_ms)
{
    if (km_scan_inited && (uint32_t)(now_ms - km_last_scan_ms) < 5U)
    {
        return 0U;
    }
    km_scan_inited = 1U;
    km_last_scan_ms = now_ms;
    return KeyMatrix_FeedRaw(km_scan_raw(), now_ms);
}

char KeyMatrix_PollChar(uint32_t now_ms)
{
    uint8_t k = KeyMatrix_PollKey(now_ms);
    return (k != 0U) ? KeyMatrix_KeyToChar(k) : '\0';
}
#endif

uint8_t KeyMatrix_GetHeldKey(void)
{
    return km_stable_key;
}

char KeyMatrix_GetHeldChar(void)
{
    return (km_stable_key != 0U) ? KeyMatrix_KeyToChar(km_stable_key) : '\0';
}
