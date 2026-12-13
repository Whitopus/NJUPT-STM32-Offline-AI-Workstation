#include "RgbLed.h"

void RgbLed_CalcRainbow(uint16_t phase_0_to_699, uint8_t *out_r, uint8_t *out_g, uint8_t *out_b)
{
    uint16_t p = (uint16_t)(phase_0_to_699 % 700U);
    uint8_t seg = (uint8_t)(p / 100U);
    uint8_t t = (uint8_t)(p % 100U);
    uint8_t r = 0U, g = 0U, b = 0U;

    if (seg == 0U)      { r = 100U; g = t; b = 0U; }
    else if (seg == 1U) { r = (uint8_t)(100U - t); g = 100U; b = 0U; }
    else if (seg == 2U) { r = 0U; g = 100U; b = t; }
    else if (seg == 3U) { r = 0U; g = (uint8_t)(100U - t); b = 100U; }
    else if (seg == 4U) { r = t; g = 0U; b = 100U; }
    else if (seg == 5U) { r = 100U; g = t; b = 100U; }
    else                { r = 100U; g = (uint8_t)(100U - t); b = (uint8_t)(100U - t); }

    if (out_r != 0) *out_r = r;
    if (out_g != 0) *out_g = g;
    if (out_b != 0) *out_b = b;
}

#ifndef HOST_TEST
static GPIO_TypeDef *rgb_ports[3] = {0, 0, 0};
static uint16_t rgb_pins[3] = {0U, 0U, 0U};
static uint8_t rgb_active_low = 0U;
static uint8_t rgb_last_color = 0xFFU;
static uint8_t rgb_pwm_mode = 0U;
static uint8_t rgb_duty[3] = {0U, 0U, 0U};
static uint8_t rgb_pwm_step = 0U;

static void rgb_enable_clk(GPIO_TypeDef *port)
{
    if (port == GPIOA) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    else if (port == GPIOB) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    else if (port == GPIOC) RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
}

static void rgb_write_ch(uint8_t idx, uint8_t on)
{
    if (rgb_ports[idx] == 0) return;
    if (rgb_active_low)
    {
        if (on) GPIO_ResetBits(rgb_ports[idx], rgb_pins[idx]);
        else GPIO_SetBits(rgb_ports[idx], rgb_pins[idx]);
    }
    else
    {
        if (on) GPIO_SetBits(rgb_ports[idx], rgb_pins[idx]);
        else GPIO_ResetBits(rgb_ports[idx], rgb_pins[idx]);
    }
}

void RgbLed_Init(GPIO_TypeDef *r_port, uint16_t r_pin,
                 GPIO_TypeDef *g_port, uint16_t g_pin,
                 GPIO_TypeDef *b_port, uint16_t b_pin,
                 uint8_t active_low)
{
    GPIO_InitTypeDef gpio;
    uint8_t i;

    rgb_ports[0] = r_port; rgb_pins[0] = r_pin;
    rgb_ports[1] = g_port; rgb_pins[1] = g_pin;
    rgb_ports[2] = b_port; rgb_pins[2] = b_pin;
    rgb_active_low = active_low ? 1U : 0U;
    rgb_last_color = 0xFFU;

    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    for (i = 0U; i < 3U; i++)
    {
        if (rgb_ports[i] != 0)
        {
            rgb_enable_clk(rgb_ports[i]);
            rgb_write_ch(i, 0U);
            gpio.GPIO_Pin = rgb_pins[i];
            GPIO_Init(rgb_ports[i], &gpio);
        }
    }
    RgbLed_SetColor(RGB_COLOR_OFF);
}

void RgbLed_SetColor(uint8_t color)
{
    rgb_pwm_mode = 0U;
    color &= 0x07U;
    if (color == rgb_last_color) return;
    rgb_last_color = color;
    rgb_write_ch(0U, (color & RGB_COLOR_RED) ? 1U : 0U);
    rgb_write_ch(1U, (color & RGB_COLOR_GREEN) ? 1U : 0U);
    rgb_write_ch(2U, (color & RGB_COLOR_BLUE) ? 1U : 0U);
}

void RgbLed_ServiceBlink(uint8_t color, uint32_t now_ms, uint16_t period_ms, uint16_t on_ms)
{
    if (period_ms > 0U && (uint16_t)(now_ms % (uint32_t)period_ms) < on_ms)
        RgbLed_SetColor(color);
    else
        RgbLed_SetColor(RGB_COLOR_OFF);
}

void RgbLed_SetDuty(uint8_t r_pct, uint8_t g_pct, uint8_t b_pct)
{
    if (r_pct > 100U) r_pct = 100U;
    if (g_pct > 100U) g_pct = 100U;
    if (b_pct > 100U) b_pct = 100U;
    rgb_duty[0] = r_pct;
    rgb_duty[1] = g_pct;
    rgb_duty[2] = b_pct;
    rgb_pwm_mode = 1U;
    rgb_last_color = 0xFFU;
    RgbLed_ServicePwm();
}

void RgbLed_ServicePwm(void)
{
    uint8_t slot;
    uint8_t i;
    uint32_t cyc;
    if (!rgb_pwm_mode) return;
    cyc = *(volatile uint32_t *)0xE0001004;
    if (cyc != 0U)
    {
        slot = (uint8_t)((cyc >> 10) & 31U);
    }
    else
    {
        slot = rgb_pwm_step;
        rgb_pwm_step = (uint8_t)((rgb_pwm_step + 1U) & 31U);
    }
    for (i = 0U; i < 3U; i++)
    {
        uint8_t on = ((uint16_t)rgb_duty[i] * 32U > (uint16_t)slot * 100U) ? 1U : 0U;
        rgb_write_ch(i, on);
    }
}

void RgbLed_ServiceRainbow(uint32_t now_ms, uint16_t period_ms, uint8_t *out_r, uint8_t *out_g, uint8_t *out_b)
{
    uint16_t phase;
    uint8_t r = 0U, g = 0U, b = 0U;
    if (period_ms == 0U) period_ms = 4000U;
    phase = (uint16_t)(((now_ms % (uint32_t)period_ms) * 700U) / (uint32_t)period_ms);
    RgbLed_CalcRainbow(phase, &r, &g, &b);
    RgbLed_SetDuty(r, g, b);
    if (out_r != 0) *out_r = r;
    if (out_g != 0) *out_g = g;
    if (out_b != 0) *out_b = b;
}
#endif
