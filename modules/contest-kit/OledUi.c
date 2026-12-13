#include "OledUi.h"
#ifndef HOST_TEST
#include "OLED.h"
#include "OLED_GFX.h"
#include "Delay.h"
#include "Tick.h"
extern void OLED_WriteCommand(uint8_t Command);
#endif
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

static uint8_t ui_next_page = 8U;
static uint8_t ui_contrast = 0xCFU;
static uint8_t ui_display_on = 1U;
static uint8_t ui_global_invert = 0U;
static uint32_t ui_last_recover_ms = 0U;

/* 5x7 紧凑 ASCII 字模表 (' ' .. '~', 每字符 5 列, 低位在上) */
static const uint8_t font5x7[95][5] = {
    {0x00,0x00,0x00,0x00,0x00}, {0x00,0x00,0x5F,0x00,0x00}, {0x00,0x07,0x00,0x07,0x00}, {0x14,0x7F,0x14,0x7F,0x14},
    {0x24,0x2A,0x7F,0x2A,0x12}, {0x23,0x13,0x08,0x64,0x62}, {0x36,0x49,0x55,0x22,0x50}, {0x00,0x05,0x03,0x00,0x00},
    {0x00,0x1C,0x22,0x41,0x00}, {0x00,0x41,0x22,0x1C,0x00}, {0x14,0x08,0x3E,0x08,0x14}, {0x08,0x08,0x3E,0x08,0x08},
    {0x00,0x50,0x30,0x00,0x00}, {0x08,0x08,0x08,0x08,0x08}, {0x00,0x60,0x60,0x00,0x00}, {0x20,0x10,0x08,0x04,0x02},
    {0x3E,0x51,0x49,0x45,0x3E}, {0x00,0x42,0x7F,0x40,0x00}, {0x42,0x61,0x51,0x49,0x46}, {0x21,0x41,0x45,0x4B,0x31},
    {0x18,0x14,0x12,0x7F,0x10}, {0x27,0x45,0x45,0x45,0x39}, {0x3C,0x4A,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03},
    {0x36,0x49,0x49,0x49,0x36}, {0x06,0x49,0x49,0x29,0x1E}, {0x00,0x36,0x36,0x00,0x00}, {0x00,0x56,0x36,0x00,0x00},
    {0x08,0x14,0x22,0x41,0x00}, {0x14,0x14,0x14,0x14,0x14}, {0x00,0x41,0x22,0x14,0x08}, {0x02,0x01,0x51,0x09,0x06},
    {0x32,0x49,0x79,0x41,0x3E}, {0x7E,0x11,0x11,0x11,0x7E}, {0x7F,0x49,0x49,0x49,0x36}, {0x3E,0x41,0x41,0x41,0x22},
    {0x7F,0x41,0x41,0x22,0x1C}, {0x7F,0x49,0x49,0x49,0x41}, {0x7F,0x09,0x09,0x09,0x01}, {0x3E,0x41,0x49,0x49,0x7A},
    {0x7F,0x08,0x08,0x08,0x7F}, {0x00,0x41,0x7F,0x41,0x00}, {0x20,0x40,0x41,0x3F,0x01}, {0x7F,0x08,0x14,0x22,0x41},
    {0x7F,0x40,0x40,0x40,0x40}, {0x7F,0x02,0x0C,0x02,0x7F}, {0x7F,0x04,0x08,0x10,0x7F}, {0x3E,0x41,0x41,0x41,0x3E},
    {0x7F,0x09,0x09,0x09,0x06}, {0x3E,0x41,0x51,0x21,0x5E}, {0x7F,0x09,0x19,0x29,0x46}, {0x46,0x49,0x49,0x49,0x31},
    {0x01,0x01,0x7F,0x01,0x01}, {0x3F,0x40,0x40,0x40,0x3F}, {0x1F,0x20,0x40,0x20,0x1F}, {0x3F,0x40,0x38,0x40,0x3F},
    {0x63,0x14,0x08,0x14,0x63}, {0x07,0x08,0x70,0x08,0x07}, {0x61,0x51,0x49,0x45,0x43}, {0x00,0x7F,0x41,0x41,0x00},
    {0x02,0x04,0x08,0x10,0x20}, {0x00,0x41,0x41,0x7F,0x00}, {0x04,0x02,0x01,0x02,0x04}, {0x40,0x40,0x40,0x40,0x40},
    {0x00,0x01,0x02,0x04,0x00}, {0x20,0x54,0x54,0x54,0x78}, {0x7F,0x48,0x44,0x44,0x38}, {0x38,0x44,0x44,0x44,0x20},
    {0x38,0x44,0x44,0x48,0x7F}, {0x38,0x54,0x54,0x54,0x18}, {0x08,0x7E,0x09,0x01,0x02}, {0x0C,0x52,0x52,0x52,0x3E},
    {0x7F,0x08,0x04,0x04,0x78}, {0x00,0x44,0x7D,0x40,0x00}, {0x20,0x40,0x44,0x3D,0x00}, {0x7F,0x10,0x28,0x44,0x00},
    {0x00,0x41,0x7F,0x40,0x00}, {0x7C,0x04,0x18,0x04,0x78}, {0x7C,0x08,0x04,0x04,0x78}, {0x38,0x44,0x44,0x44,0x38},
    {0x7C,0x14,0x14,0x14,0x08}, {0x08,0x14,0x14,0x18,0x7C}, {0x7C,0x08,0x04,0x04,0x08}, {0x48,0x54,0x54,0x54,0x20},
    {0x04,0x3F,0x44,0x40,0x20}, {0x3C,0x40,0x40,0x20,0x7C}, {0x1C,0x20,0x40,0x20,0x1C}, {0x3C,0x40,0x30,0x40,0x3C},
    {0x44,0x28,0x10,0x28,0x44}, {0x0C,0x50,0x50,0x50,0x3C}, {0x44,0x64,0x54,0x4C,0x44}, {0x00,0x08,0x36,0x41,0x00},
    {0x00,0x00,0x7F,0x00,0x00}, {0x00,0x41,0x36,0x08,0x00}, {0x10,0x08,0x08,0x10,0x08}
};

void OledUi_BusRecover(void)
{
#ifndef HOST_TEST
    GPIO_InitTypeDef gpio;
    uint8_t i;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
    gpio.GPIO_Pin = GPIO_Pin_8 | GPIO_Pin_9;
    gpio.GPIO_Mode = GPIO_Mode_Out_OD;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOB, &gpio);

    GPIO_SetBits(GPIOB, GPIO_Pin_9);
    GPIO_SetBits(GPIOB, GPIO_Pin_8);
    Delay_us(5U);
    for (i = 0U; i < 9U; i++)
    {
        GPIO_ResetBits(GPIOB, GPIO_Pin_8);
        Delay_us(5U);
        GPIO_SetBits(GPIOB, GPIO_Pin_8);
        Delay_us(5U);
    }
    GPIO_ResetBits(GPIOB, GPIO_Pin_9);
    Delay_us(5U);
    GPIO_SetBits(GPIOB, GPIO_Pin_8);
    Delay_us(5U);
    GPIO_SetBits(GPIOB, GPIO_Pin_9);
    Delay_us(5U);
#endif
}

void OledUi_Init(void)
{
    ui_contrast = 0xCFU;
    ui_display_on = 1U;
    ui_global_invert = 0U;
    OledUi_BusRecover();
#ifndef HOST_TEST
    OLED_Init();
    OLED_GFX_Init();
    ui_last_recover_ms = Tick_GetMs();
#else
    OLED_GFX_Clear();
#endif
    ui_next_page = 8U;
}

static void ui_reinit_ssd1306(void)
{
#ifndef HOST_TEST
    ui_last_recover_ms = Tick_GetMs();
    if (ui_display_on == 0U) return;
    OledUi_BusRecover();
    OLED_WriteCommand(0xD5U);
    OLED_WriteCommand(0x80U);
    OLED_WriteCommand(0xA8U);
    OLED_WriteCommand(0x3FU);
    OLED_WriteCommand(0xD3U);
    OLED_WriteCommand(0x00U);
    OLED_WriteCommand(0x40U);
    OLED_WriteCommand(0xA1U);
    OLED_WriteCommand(0xC8U);
    OLED_WriteCommand(0xDAU);
    OLED_WriteCommand(0x12U);
    OLED_WriteCommand(0x81U);
    OLED_WriteCommand(ui_contrast);
    OLED_WriteCommand(0xD9U);
    OLED_WriteCommand(0xF1U);
    OLED_WriteCommand(0xDBU);
    OLED_WriteCommand(0x30U);
    OLED_WriteCommand(0xA4U);
    OLED_WriteCommand(ui_global_invert ? 0xA7U : 0xA6U);
    OLED_WriteCommand(0x8DU);
    OLED_WriteCommand(0x14U);
    OLED_WriteCommand(0x20U);
    OLED_WriteCommand(0x02U);
    OLED_WriteCommand(0xAFU);
    OLED_GFX_ForceFullRefresh();
#endif
}

void OledUi_RecoverDisplay(void)
{
#ifndef HOST_TEST
    if (ui_display_on == 0U) return;
    ui_reinit_ssd1306();
    ui_next_page = 0U;
#endif
}

uint8_t OledUi_BeginFrame(void)
{
    if (ui_next_page < 8U) return 0U;
#ifndef HOST_TEST
    if (ui_display_on != 0U && (uint32_t)(Tick_GetMs() - ui_last_recover_ms) >= 3000U)
    {
        ui_reinit_ssd1306();
    }
#endif
    OLED_GFX_Clear();
    return 1U;
}

void OledUi_CommitFrame(void)
{
    ui_next_page = 0U;
}

void OledUi_Service(void)
{
    if (ui_next_page < 8U)
    {
        OLED_GFX_SendPage(ui_next_page++);
    }
#ifndef HOST_TEST
    else if (ui_display_on != 0U && (uint32_t)(Tick_GetMs() - ui_last_recover_ms) >= 3000U)
    {
        OledUi_RecoverDisplay();
    }
#endif
}

uint8_t OledUi_IsBusy(void)
{
    return (ui_next_page < 8U) ? 1U : 0U;
}

static void ui_format_pad(char *buf, size_t buf_sz, uint8_t target_cols, const char *fmt, va_list ap)
{
    int n;
    size_t i;
    size_t len;

    n = vsnprintf(buf, buf_sz, fmt, ap);
    if (n < 0) buf[0] = '\0';
    buf[buf_sz - 1U] = '\0';

    len = strlen(buf);
    for (i = 0U; i < len; i++)
    {
        if ((uint8_t)buf[i] < 32U || (uint8_t)buf[i] > 126U) buf[i] = ' ';
    }
    while (len < target_cols && len + 1U < buf_sz)
    {
        buf[len++] = ' ';
    }
    buf[target_cols] = '\0';
}

static void ui_draw_char8x16(uint8_t x, uint8_t y, char ch, uint8_t invert)
{
    uint8_t col;
    uint8_t bit;
    uint8_t top_b;
    uint8_t bot_b;
    uint8_t fg = invert ? 0U : 1U;
    uint8_t bg = invert ? 1U : 0U;

    if (ch < ' ' || ch > '~') ch = ' ';
    for (col = 0U; col < 8U; col++)
    {
        top_b = OLED_F8x16[(uint8_t)(ch - ' ')][col];
        bot_b = OLED_F8x16[(uint8_t)(ch - ' ')][col + 8U];
        for (bit = 0U; bit < 8U; bit++)
        {
            OLED_GFX_SetPixel((int16_t)(x + col), (int16_t)(y + bit),
                              ((top_b & (1U << bit)) != 0U) ? fg : bg);
            OLED_GFX_SetPixel((int16_t)(x + col), (int16_t)(y + 8U + bit),
                              ((bot_b & (1U << bit)) != 0U) ? fg : bg);
        }
    }
}

static void ui_draw_char16x32(uint8_t x, uint8_t y, char ch, uint8_t invert)
{
    uint8_t col;
    uint8_t bit;
    uint8_t top_b;
    uint8_t bot_b;
    uint8_t fg = invert ? 0U : 1U;
    uint8_t bg = invert ? 1U : 0U;
    uint8_t c_top;
    uint8_t c_bot;
    int16_t px;
    int16_t py_top;
    int16_t py_bot;

    if (ch < ' ' || ch > '~') ch = ' ';
    for (col = 0U; col < 8U; col++)
    {
        top_b = OLED_F8x16[(uint8_t)(ch - ' ')][col];
        bot_b = OLED_F8x16[(uint8_t)(ch - ' ')][col + 8U];
        px = (int16_t)x + (int16_t)(col * 2U);
        for (bit = 0U; bit < 8U; bit++)
        {
            c_top = ((top_b & (1U << bit)) != 0U) ? fg : bg;
            py_top = (int16_t)y + (int16_t)(bit * 2U);
            OLED_GFX_SetPixel(px, py_top, c_top);
            OLED_GFX_SetPixel((int16_t)(px + 1), py_top, c_top);
            OLED_GFX_SetPixel(px, (int16_t)(py_top + 1), c_top);
            OLED_GFX_SetPixel((int16_t)(px + 1), (int16_t)(py_top + 1), c_top);

            c_bot = ((bot_b & (1U << bit)) != 0U) ? fg : bg;
            py_bot = (int16_t)y + 16 + (int16_t)(bit * 2U);
            OLED_GFX_SetPixel(px, py_bot, c_bot);
            OLED_GFX_SetPixel((int16_t)(px + 1), py_bot, c_bot);
            OLED_GFX_SetPixel(px, (int16_t)(py_bot + 1), c_bot);
            OLED_GFX_SetPixel((int16_t)(px + 1), (int16_t)(py_bot + 1), c_bot);
        }
    }
}

void OledUi_DrawRow(uint8_t row_0_to_3, const char *fmt, ...)
{
    char buf[24];
    va_list ap;

    if (row_0_to_3 > 3U || fmt == 0) return;
    va_start(ap, fmt);
    ui_format_pad(buf, sizeof(buf), 16U, fmt, ap);
    va_end(ap);

    OLED_GFX_ShowString(0U, (uint8_t)(row_0_to_3 * 16U), buf);
}

void OledUi_DrawRowInvert(uint8_t row_0_to_3, const char *fmt, ...)
{
    char buf[24];
    va_list ap;
    uint8_t i;
    uint8_t y;

    if (row_0_to_3 > 3U || fmt == 0) return;
    va_start(ap, fmt);
    ui_format_pad(buf, sizeof(buf), 16U, fmt, ap);
    va_end(ap);

    y = (uint8_t)(row_0_to_3 * 16U);
    for (i = 0U; i < 16U; i++)
    {
        ui_draw_char8x16((uint8_t)(i * 8U), y, buf[i], 1U);
    }
}

void OledUi_DrawStr(uint8_t x, uint8_t y, const char *str, uint8_t invert)
{
    uint16_t cur_x = x;

    if (str == 0) return;
    while (*str != '\0' && cur_x < 128U)
    {
        ui_draw_char8x16((uint8_t)cur_x, y, *str++, invert);
        cur_x += 8U;
    }
}

void OledUi_DrawBigStr(uint8_t x, uint8_t y, const char *str, uint8_t invert)
{
    uint16_t cur_x = x;

    if (str == 0) return;
    while (*str != '\0' && cur_x < 128U)
    {
        ui_draw_char16x32((uint8_t)cur_x, y, *str++, invert);
        cur_x += 16U;
    }
}

void OledUi_DrawSmallStr(uint8_t x, uint8_t y, const char *str, uint8_t invert)
{
    uint8_t col;
    uint8_t row;
    uint8_t bits;
    uint8_t fg = invert ? 0U : 1U;
    uint8_t bg = invert ? 1U : 0U;

    if (str == 0) return;
    while (*str != '\0' && x <= 122U)
    {
        char ch = *str++;
        if (ch < ' ' || ch > '~') ch = ' ';
        for (col = 0U; col < 5U; col++)
        {
            bits = font5x7[(uint8_t)(ch - ' ')][col];
            for (row = 0U; row < 8U; row++)
            {
                uint8_t on = (row < 7U && ((bits & (1U << row)) != 0U)) ? 1U : 0U;
                OLED_GFX_SetPixel((int16_t)(x + col), (int16_t)(y + row), on ? fg : bg);
            }
        }
        for (row = 0U; row < 8U; row++)
        {
            OLED_GFX_SetPixel((int16_t)(x + 5U), (int16_t)(y + row), bg);
        }
        x = (uint8_t)(x + 6U);
    }
}

void OledUi_DrawSmallRow(uint8_t row_0_to_7, const char *fmt, ...)
{
    char buf[28];
    va_list ap;

    if (row_0_to_7 > 7U || fmt == 0) return;
    va_start(ap, fmt);
    ui_format_pad(buf, sizeof(buf), 21U, fmt, ap);
    va_end(ap);

    OledUi_DrawSmallStr(0U, (uint8_t)(row_0_to_7 * 8U), buf, 0U);
}

void OledUi_DrawSmallRowInvert(uint8_t row_0_to_7, const char *fmt, ...)
{
    char buf[28];
    va_list ap;

    if (row_0_to_7 > 7U || fmt == 0) return;
    va_start(ap, fmt);
    ui_format_pad(buf, sizeof(buf), 21U, fmt, ap);
    va_end(ap);

    OledUi_DrawSmallStr(0U, (uint8_t)(row_0_to_7 * 8U), buf, 1U);
}

void OledUi_DrawBitmap16x16(uint8_t x, uint8_t y, const uint16_t rows[16])
{
    uint8_t r;
    uint8_t c;
    if (rows == 0) return;
    for (r = 0U; r < 16U; r++)
    {
        for (c = 0U; c < 16U; c++)
        {
            if ((rows[r] & (uint16_t)(0x8000U >> c)) != 0U)
            {
                OLED_GFX_SetPixel((int16_t)(x + c), (int16_t)(y + r), 1U);
            }
        }
    }
}

void OledUi_DrawGlyphs16x16(uint8_t x, uint8_t y, const uint16_t (*glyphs)[16], uint8_t count)
{
    uint8_t i;
    if (glyphs == 0) return;
    for (i = 0U; i < count; i++)
    {
        if ((uint16_t)x + (uint16_t)i * 16U >= 128U) break;
        OledUi_DrawBitmap16x16((uint8_t)(x + i * 16U), y, glyphs[i]);
    }
}

void OledUi_DrawBitmap(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *bytes)
{
    uint8_t row_bytes;
    uint8_t r;
    uint8_t c;
    if (bytes == 0 || w == 0U || h == 0U) return;
    row_bytes = (uint8_t)((w + 7U) / 8U);
    for (r = 0U; r < h; r++)
    {
        for (c = 0U; c < w; c++)
        {
            uint8_t b = bytes[(uint16_t)r * row_bytes + (c >> 3)];
            if ((b & (uint8_t)(0x80U >> (c & 7U))) != 0U)
            {
                OLED_GFX_SetPixel((int16_t)(x + c), (int16_t)(y + r), 1U);
            }
        }
    }
}

void OledUi_DrawRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t filled)
{
    uint8_t ix;
    uint8_t iy;
    if (w == 0U || h == 0U) return;

    if (filled)
    {
        for (ix = 0U; ix < w; ix++)
        {
            for (iy = 0U; iy < h; iy++)
            {
                OLED_GFX_SetPixel((int16_t)(x + ix), (int16_t)(y + iy), 1U);
            }
        }
    }
    else
    {
        OLED_GFX_DrawLine((int16_t)x, (int16_t)y, (int16_t)(x + w - 1U), (int16_t)y, 0U);
        OLED_GFX_DrawLine((int16_t)x, (int16_t)(y + h - 1U), (int16_t)(x + w - 1U), (int16_t)(y + h - 1U), 0U);
        OLED_GFX_DrawLine((int16_t)x, (int16_t)y, (int16_t)x, (int16_t)(y + h - 1U), 0U);
        OLED_GFX_DrawLine((int16_t)(x + w - 1U), (int16_t)y, (int16_t)(x + w - 1U), (int16_t)(y + h - 1U), 0U);
    }
}

void OledUi_ClearRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h)
{
    uint8_t ix;
    uint8_t iy;
    for (ix = 0U; ix < w; ix++)
    {
        for (iy = 0U; iy < h; iy++)
        {
            OLED_GFX_SetPixel((int16_t)(x + ix), (int16_t)(y + iy), 0U);
        }
    }
}

static void ui_draw_hline(int16_t x0, int16_t x1, int16_t y)
{
    int32_t ix;
    int16_t tmp;

    if (y < 0 || y > 63) return;
    if (x0 > x1)
    {
        tmp = x0;
        x0 = x1;
        x1 = tmp;
    }
    if (x1 < 0 || x0 > 127) return;
    if (x0 < 0) x0 = 0;
    if (x1 > 127) x1 = 127;
    for (ix = (int32_t)x0; ix <= (int32_t)x1; ix++)
    {
        OLED_GFX_SetPixel((int16_t)ix, y, 1U);
    }
}

void OledUi_DrawCircle(int16_t cx, int16_t cy, uint8_t r, uint8_t filled)
{
    int16_t x;
    int16_t y;
    int16_t err;

    if (r == 0U)
    {
        OLED_GFX_SetPixel(cx, cy, 1U);
        return;
    }

    x = (int16_t)r;
    y = 0;
    err = (int16_t)(1 - (int16_t)r);
    while (x >= y)
    {
        if (filled != 0U)
        {
            ui_draw_hline((int16_t)(cx - x), (int16_t)(cx + x), (int16_t)(cy + y));
            ui_draw_hline((int16_t)(cx - x), (int16_t)(cx + x), (int16_t)(cy - y));
            ui_draw_hline((int16_t)(cx - y), (int16_t)(cx + y), (int16_t)(cy + x));
            ui_draw_hline((int16_t)(cx - y), (int16_t)(cx + y), (int16_t)(cy - x));
        }
        else
        {
            OLED_GFX_SetPixel((int16_t)(cx + x), (int16_t)(cy + y), 1U);
            OLED_GFX_SetPixel((int16_t)(cx - x), (int16_t)(cy + y), 1U);
            OLED_GFX_SetPixel((int16_t)(cx + x), (int16_t)(cy - y), 1U);
            OLED_GFX_SetPixel((int16_t)(cx - x), (int16_t)(cy - y), 1U);
            OLED_GFX_SetPixel((int16_t)(cx + y), (int16_t)(cy + x), 1U);
            OLED_GFX_SetPixel((int16_t)(cx - y), (int16_t)(cy + x), 1U);
            OLED_GFX_SetPixel((int16_t)(cx + y), (int16_t)(cy - x), 1U);
            OLED_GFX_SetPixel((int16_t)(cx - y), (int16_t)(cy - x), 1U);
        }
        y++;
        if (err < 0)
        {
            err = (int16_t)(err + 2 * y + 1);
        }
        else
        {
            x--;
            err = (int16_t)(err + 2 * (y - x) + 1);
        }
    }
}

void OledUi_DrawProgressBar(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t pct)
{
    uint8_t fill_w;

    if (w < 4U || h < 4U) return;
    if (pct > 100U) pct = 100U;

    OledUi_DrawRect(x, y, w, h, 0U);
    OledUi_ClearRect((uint8_t)(x + 1U), (uint8_t)(y + 1U), (uint8_t)(w - 2U), (uint8_t)(h - 2U));
    fill_w = (uint8_t)(((uint16_t)(w - 2U) * (uint16_t)pct + 50U) / 100U);
    if (fill_w > 0U)
    {
        OledUi_DrawRect((uint8_t)(x + 1U), (uint8_t)(y + 1U), fill_w, (uint8_t)(h - 2U), 1U);
    }
}

void OledUi_DrawWaveEx(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
                       const uint16_t *samples, uint8_t count,
                       uint16_t y_max, uint16_t ref_val)
{
    uint8_t i;
    uint16_t x_right;
    uint16_t y_bot;
    uint16_t y_plot_bot;
    uint16_t plot_w;
    uint16_t plot_h;
    uint16_t prev_x;
    uint16_t prev_y;

    if (samples == 0 || count < 2U || y_max == 0U || w < 4U || h < 4U) return;

    x_right = (uint16_t)x + (uint16_t)w - 1U;
    y_bot = (uint16_t)y + (uint16_t)h - 1U;
    y_plot_bot = y_bot - 1U;
    plot_w = (uint16_t)w - 1U;
    plot_h = (uint16_t)h - 2U;
    prev_x = x;
    prev_y = y_plot_bot;

    OLED_GFX_DrawLine((int16_t)x, (int16_t)y, (int16_t)x, (int16_t)y_bot, 0U);
    OLED_GFX_DrawLine((int16_t)x, (int16_t)y_bot, (int16_t)x_right, (int16_t)y_bot, 0U);

    if (ref_val > 0U && ref_val <= y_max)
    {
        uint16_t ref_y = (uint16_t)(y_plot_bot - ((uint32_t)ref_val * plot_h + y_max / 2U) / y_max);
        OLED_GFX_DrawLine((int16_t)(x + 1U), (int16_t)ref_y, (int16_t)x_right, (int16_t)ref_y, 1U);
    }

    for (i = 0U; i < count; i++)
    {
        uint32_t v = samples[i];
        uint16_t px;
        uint16_t py;
        if (v > y_max) v = y_max;
        px = (uint16_t)(x + (uint32_t)i * plot_w / (uint32_t)(count - 1U));
        py = (uint16_t)(y_plot_bot - (v * plot_h + y_max / 2U) / y_max);
        if (i > 0U)
        {
            OLED_GFX_DrawLine((int16_t)prev_x, (int16_t)prev_y, (int16_t)px, (int16_t)py, 0U);
        }
        prev_x = px;
        prev_y = py;
    }
}

void OledUi_DrawWave(const uint16_t *samples, uint8_t count, uint16_t y_max)
{
    OledUi_DrawWaveEx(4U, 32U, 124U, 32U, samples, count, y_max, 0U);
}

void OledUi_SetContrast(uint8_t level)
{
    ui_contrast = level;
    OLED_WriteCommand(0x81U);
    OLED_WriteCommand(level);
}

void OledUi_SetDisplayOn(uint8_t on)
{
    ui_display_on = on ? 1U : 0U;
    OLED_WriteCommand(on ? 0xAFU : 0xAEU);
}

void OledUi_SetGlobalInvert(uint8_t invert)
{
    ui_global_invert = invert ? 1U : 0U;
    OLED_WriteCommand(invert ? 0xA7U : 0xA6U);
}

void OledUi_DrawPixel(int16_t x, int16_t y, uint8_t color)
{
    OLED_GFX_SetPixel(x, y, color);
}

void OledUi_DrawLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint8_t dotted)
{
    OLED_GFX_DrawLine(x0, y0, x1, y1, dotted);
}

void OledUi_DrawHLine(uint8_t x, uint8_t y, uint8_t len, uint8_t dotted)
{
    if (len == 0U) return;
    OLED_GFX_DrawLine((int16_t)x, (int16_t)y, (int16_t)((uint16_t)x + (uint16_t)len - 1U), (int16_t)y, dotted);
}

void OledUi_DrawVLine(uint8_t x, uint8_t y, uint8_t len, uint8_t dotted)
{
    if (len == 0U) return;
    OLED_GFX_DrawLine((int16_t)x, (int16_t)y, (int16_t)x, (int16_t)((uint16_t)y + (uint16_t)len - 1U), dotted);
}

void OledUi_DrawRoundRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h)
{
    int16_t x0;
    int16_t y0;
    int16_t x1;
    int16_t y1;

    if (w == 0U || h == 0U) return;
    if (w < 4U || h < 4U)
    {
        OledUi_DrawRect(x, y, w, h, 0U);
        return;
    }
    x0 = (int16_t)x;
    y0 = (int16_t)y;
    x1 = (int16_t)((uint16_t)x + (uint16_t)w - 1U);
    y1 = (int16_t)((uint16_t)y + (uint16_t)h - 1U);
    OLED_GFX_DrawLine((int16_t)(x0 + 1), y0, (int16_t)(x1 - 1), y0, 0U);
    OLED_GFX_DrawLine((int16_t)(x0 + 1), y1, (int16_t)(x1 - 1), y1, 0U);
    OLED_GFX_DrawLine(x0, (int16_t)(y0 + 1), x0, (int16_t)(y1 - 1), 0U);
    OLED_GFX_DrawLine(x1, (int16_t)(y0 + 1), x1, (int16_t)(y1 - 1), 0U);
}

void OledUi_DrawVBar(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t pct)
{
    uint8_t fill_h;
    uint8_t start_y;

    if (w < 4U || h < 4U) return;
    if (pct > 100U) pct = 100U;

    OledUi_DrawRect(x, y, w, h, 0U);
    OledUi_ClearRect((uint8_t)(x + 1U), (uint8_t)(y + 1U), (uint8_t)(w - 2U), (uint8_t)(h - 2U));
    fill_h = (uint8_t)(((uint16_t)(h - 2U) * (uint16_t)pct + 50U) / 100U);
    if (fill_h > 0U)
    {
        start_y = (uint8_t)((uint16_t)y + (uint16_t)h - 1U - (uint16_t)fill_h);
        OledUi_DrawRect((uint8_t)(x + 1U), start_y, (uint8_t)(w - 2U), fill_h, 1U);
    }
}

void OledUi_DrawGrid(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t cols, uint8_t rows)
{
    uint8_t i;
    uint16_t pos;
    uint16_t p;

    if (w < 4U || h < 4U) return;
    OledUi_DrawRect(x, y, w, h, 0U);

    if (cols > 1U)
    {
        for (i = 1U; i < cols; i++)
        {
            pos = (uint16_t)x + (uint16_t)i * (uint16_t)(w - 1U) / (uint16_t)cols;
            for (p = (uint16_t)y + 2U; p < (uint16_t)y + (uint16_t)h - 1U; p += 3U)
            {
                OLED_GFX_SetPixel((int16_t)pos, (int16_t)p, 1U);
            }
        }
    }
    if (rows > 1U)
    {
        for (i = 1U; i < rows; i++)
        {
            pos = (uint16_t)y + (uint16_t)i * (uint16_t)(h - 1U) / (uint16_t)rows;
            for (p = (uint16_t)x + 2U; p < (uint16_t)x + (uint16_t)w - 1U; p += 4U)
            {
                OLED_GFX_SetPixel((int16_t)p, (int16_t)pos, 1U);
            }
        }
    }
}

void OledUi_DrawBitmap16x16Ex(uint8_t x, uint8_t y, const uint16_t rows[16], uint8_t invert)
{
    uint8_t r;
    uint8_t c;
    uint8_t fg;
    uint8_t bg;

    if (rows == 0) return;
    fg = invert ? 0U : 1U;
    bg = invert ? 1U : 0U;
    for (r = 0U; r < 16U; r++)
    {
        for (c = 0U; c < 16U; c++)
        {
            OLED_GFX_SetPixel((int16_t)(x + c), (int16_t)(y + r),
                              ((rows[r] & (uint16_t)(0x8000U >> c)) != 0U) ? fg : bg);
        }
    }
}

void OledUi_DrawGlyphs16x16Ex(uint8_t x, uint8_t y, const uint16_t (*glyphs)[16], uint8_t count, uint8_t invert)
{
    uint8_t i;

    if (glyphs == 0) return;
    for (i = 0U; i < count; i++)
    {
        if ((uint16_t)x + (uint16_t)i * 16U >= 128U) break;
        OledUi_DrawBitmap16x16Ex((uint8_t)(x + i * 16U), y, glyphs[i], invert);
    }
}

/* Five ink columns plus a spacer. Same MSB-first rows as DrawBitmapEx. */
static const uint8_t ui_symbols[][8] = {
    {0x70, 0x88, 0x88, 0x70, 0x00, 0x00, 0x00, 0x00}, /* DEGREE */
    {0x20, 0x20, 0xF8, 0x20, 0x20, 0x00, 0xF8, 0x00}, /* PLUS_MINUS */
    {0x70, 0x88, 0x88, 0x88, 0x50, 0x50, 0xD8, 0x00}, /* OHM */
    {0x00, 0x00, 0x90, 0x90, 0x90, 0xE8, 0x80, 0x80}, /* MICRO */
    {0x00, 0x88, 0x50, 0x20, 0x50, 0x88, 0x00, 0x00}, /* MUL */
    {0x00, 0x20, 0x00, 0xF8, 0x00, 0x20, 0x00, 0x00}, /* DIV */
    {0x08, 0x30, 0xC0, 0x30, 0x08, 0x00, 0xF8, 0x00}, /* LE */
    {0x80, 0x60, 0x18, 0x60, 0x80, 0x00, 0xF8, 0x00}, /* GE */
    {0x08, 0x10, 0xF8, 0x20, 0xF8, 0x40, 0x80, 0x00}, /* NE */
    {0x00, 0x48, 0xB0, 0x00, 0x48, 0xB0, 0x00, 0x00}, /* APPROX */
    {0x20, 0x70, 0xA8, 0x20, 0x20, 0x20, 0x20, 0x00}, /* UP */
    {0x20, 0x20, 0x20, 0x20, 0xA8, 0x70, 0x20, 0x00}, /* DOWN */
    {0x00, 0x20, 0x40, 0xF8, 0x40, 0x20, 0x00, 0x00}, /* LEFT */
    {0x00, 0x20, 0x10, 0xF8, 0x10, 0x20, 0x00, 0x00}, /* RIGHT */
    {0x00, 0x08, 0x08, 0x10, 0x90, 0x60, 0x20, 0x00}, /* CHECK */
    {0x00, 0x88, 0xD8, 0x70, 0xD8, 0x88, 0x00, 0x00}, /* CROSS */
    {0x20, 0x30, 0x28, 0x20, 0x20, 0xE0, 0xE0, 0x00}, /* NOTE */
    {0x00, 0x70, 0xF8, 0xF8, 0xF8, 0x70, 0x00, 0x00}, /* DOT */
    {0x00, 0x70, 0x88, 0x88, 0x88, 0x70, 0x00, 0x00}, /* CIRCLE */
    {0x00, 0x20, 0x20, 0x70, 0x70, 0xF8, 0x00, 0x00}, /* TRI_UP */
    {0x00, 0xF8, 0x70, 0x70, 0x20, 0x20, 0x00, 0x00}, /* TRI_DOWN */
    {0x08, 0x18, 0x38, 0x78, 0x38, 0x18, 0x08, 0x00}, /* TRI_LEFT */
    {0x80, 0xC0, 0xE0, 0xF0, 0xE0, 0xC0, 0x80, 0x00}, /* TRI_RIGHT */
};

void OledUi_DrawSymbol6x8(uint8_t x, uint8_t y, uint8_t sym, uint8_t invert)
{
    if (sym < sizeof(ui_symbols) / sizeof(ui_symbols[0]))
        OledUi_DrawBitmapEx(x, y, 6U, 8U, ui_symbols[sym], invert);
}

void OledUi_DrawBitmapEx(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *bytes, uint8_t invert)
{
    uint8_t row_bytes;
    uint8_t r;
    uint8_t c;
    uint8_t fg;
    uint8_t bg;
    uint8_t b;

    if (bytes == 0 || w == 0U || h == 0U) return;
    row_bytes = (uint8_t)(((uint16_t)w + 7U) / 8U);
    fg = invert ? 0U : 1U;
    bg = invert ? 1U : 0U;
    for (r = 0U; r < h; r++)
    {
        for (c = 0U; c < w; c++)
        {
            b = bytes[(uint16_t)r * row_bytes + (c >> 3)];
            OLED_GFX_SetPixel((int16_t)(x + c), (int16_t)(y + r),
                              ((b & (uint8_t)(0x80U >> (c & 7U))) != 0U) ? fg : bg);
        }
    }
}

static size_t ui_vformat_clean(char *buf, size_t buf_sz, const char *fmt, va_list ap)
{
    int n;
    size_t i;
    size_t len;

    if (buf == 0 || buf_sz == 0U) return 0U;
    if (fmt == 0)
    {
        buf[0] = '\0';
        return 0U;
    }
    n = vsnprintf(buf, buf_sz, fmt, ap);
    if (n < 0) buf[0] = '\0';
    buf[buf_sz - 1U] = '\0';

    len = strlen(buf);
    for (i = 0U; i < len; i++)
    {
        if ((uint8_t)buf[i] < 32U || (uint8_t)buf[i] > 126U) buf[i] = ' ';
    }
    return len;
}

static uint8_t ui_calc_align_x(size_t len, uint8_t char_w, uint8_t align)
{
    uint16_t tw;

    tw = (uint16_t)len * (uint16_t)char_w;
    if (tw >= 128U) return 0U;
    if (align == OLED_UI_ALIGN_CENTER) return (uint8_t)((128U - tw) / 2U);
    if (align == OLED_UI_ALIGN_RIGHT) return (uint8_t)(128U - tw);
    return 0U;
}

void OledUi_DrawStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...)
{
    char buf[32];
    va_list ap;

    if (fmt == 0) return;
    va_start(ap, fmt);
    ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    OledUi_DrawStr(x, y, buf, invert);
}

void OledUi_DrawSmallStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...)
{
    char buf[32];
    va_list ap;

    if (fmt == 0) return;
    va_start(ap, fmt);
    ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    OledUi_DrawSmallStr(x, y, buf, invert);
}

void OledUi_DrawBigStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...)
{
    char buf[16];
    va_list ap;

    if (fmt == 0) return;
    va_start(ap, fmt);
    ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    OledUi_DrawBigStr(x, y, buf, invert);
}

void OledUi_DrawStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...)
{
    char buf[32];
    va_list ap;
    size_t len;
    uint8_t x;

    if (fmt == 0) return;
    va_start(ap, fmt);
    len = ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    x = ui_calc_align_x(len, 8U, align);
    OledUi_DrawStr(x, y, buf, invert);
}

void OledUi_DrawSmallStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...)
{
    char buf[32];
    va_list ap;
    size_t len;
    uint8_t x;

    if (fmt == 0) return;
    va_start(ap, fmt);
    len = ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    x = ui_calc_align_x(len, 6U, align);
    OledUi_DrawSmallStr(x, y, buf, invert);
}

void OledUi_DrawBigStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...)
{
    char buf[16];
    va_list ap;
    size_t len;
    uint8_t x;

    if (fmt == 0) return;
    va_start(ap, fmt);
    len = ui_vformat_clean(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    x = ui_calc_align_x(len, 16U, align);
    OledUi_DrawBigStr(x, y, buf, invert);
}

static void ui_fill_split_buf(char *buf, uint8_t cols, const char *left_str, const char *right_str)
{
    uint8_t i;
    size_t l_len;
    size_t r_len;
    uint8_t r_start;

    for (i = 0U; i < cols; i++) buf[i] = ' ';
    buf[cols] = '\0';

    if (left_str != 0)
    {
        l_len = strlen(left_str);
        if (l_len > cols) l_len = cols;
        for (i = 0U; i < (uint8_t)l_len; i++)
        {
            buf[i] = ((uint8_t)left_str[i] < 32U || (uint8_t)left_str[i] > 126U) ? ' ' : left_str[i];
        }
    }
    if (right_str != 0)
    {
        r_len = strlen(right_str);
        if (r_len >= cols)
        {
            for (i = 0U; i < cols; i++)
            {
                buf[i] = ((uint8_t)right_str[i] < 32U || (uint8_t)right_str[i] > 126U) ? ' ' : right_str[i];
            }
        }
        else if (r_len > 0U)
        {
            r_start = (uint8_t)(cols - (uint8_t)r_len);
            for (i = 0U; i < (uint8_t)r_len; i++)
            {
                buf[r_start + i] = ((uint8_t)right_str[i] < 32U || (uint8_t)right_str[i] > 126U) ? ' ' : right_str[i];
            }
        }
    }
}

void OledUi_DrawSplitRow(uint8_t row_0_to_3, uint8_t invert, const char *left_str, const char *right_str)
{
    char buf[20];
    uint8_t i;
    uint8_t y;

    if (row_0_to_3 > 3U) return;
    ui_fill_split_buf(buf, 16U, left_str, right_str);
    y = (uint8_t)(row_0_to_3 * 16U);
    for (i = 0U; i < 16U; i++)
    {
        ui_draw_char8x16((uint8_t)(i * 8U), y, buf[i], invert);
    }
}

void OledUi_DrawSplitSmallRow(uint8_t row_0_to_7, uint8_t invert, const char *left_str, const char *right_str)
{
    char buf[24];
    uint8_t y;

    if (row_0_to_7 > 7U) return;
    ui_fill_split_buf(buf, 21U, left_str, right_str);
    y = (uint8_t)(row_0_to_7 * 8U);
    OledUi_DrawSmallStr(0U, y, buf, invert);
    if (invert != 0U)
    {
        OledUi_DrawRect(126U, y, 2U, 8U, 1U);
    }
}

uint8_t OledUi_CalcCenterX(uint8_t total_px)
{
    if (total_px >= 128U) return 0U;
    return (uint8_t)((128U - total_px) / 2U);
}

uint8_t OledUi_CalcScrollTop(uint8_t selected, uint8_t total, uint8_t visible, uint8_t current_top)
{
    if (total == 0U || visible == 0U || total <= visible) return 0U;
    if (selected >= total) selected = (uint8_t)(total - 1U);
    if (selected < current_top) current_top = selected;
    else if (selected >= (uint8_t)(current_top + visible)) current_top = (uint8_t)(selected - visible + 1U);
    if (current_top > (uint8_t)(total - visible)) current_top = (uint8_t)(total - visible);
    return current_top;
}

void OledUi_DrawSplitBar(uint8_t x, uint8_t y, uint8_t w, uint8_t invert, const char *left_str, const char *right_str)
{
    char buf[20];
    uint8_t cols;
    uint8_t lx;
    uint8_t i;

    if (w < 8U || x >= 128U || y >= 64U) return;
    if ((uint16_t)x + (uint16_t)w > 128U) w = (uint8_t)(128U - x);

    if (invert != 0U)
    {
        OledUi_DrawRect(x, y, w, 16U, 1U);
    }
    else
    {
        OledUi_ClearRect(x, y, w, 16U);
    }

    cols = (uint8_t)(w / 8U);
    if (cols > 16U) cols = 16U;
    lx = (uint8_t)(x + (uint8_t)((w - (uint8_t)(cols * 8U)) / 2U));
    ui_fill_split_buf(buf, cols, left_str, right_str);
    for (i = 0U; i < cols; i++)
    {
        ui_draw_char8x16((uint8_t)(lx + i * 8U), y, buf[i], invert);
    }
}

void OledUi_DrawScrollBar(uint8_t x, uint8_t y, uint8_t h, uint8_t top, uint8_t visible, uint8_t total)
{
    uint8_t thumb_h;
    uint8_t max_top;
    uint8_t thumb_y;

    if (h < 6U || visible == 0U || total <= visible) return;
    OledUi_DrawVLine((uint8_t)(x + 1U), y, h, 1U);
    thumb_h = (uint8_t)(((uint16_t)h * (uint16_t)visible) / (uint16_t)total);
    if (thumb_h < 4U) thumb_h = 4U;
    if (thumb_h > h) thumb_h = h;
    max_top = (uint8_t)(total - visible);
    if (top > max_top) top = max_top;
    thumb_y = (uint8_t)(y + (uint8_t)(((uint16_t)(h - thumb_h) * (uint16_t)top) / (uint16_t)max_top));
    OledUi_DrawRect(x, thumb_y, 3U, thumb_h, 1U);
}


/* 0..90 度每 5 度 Q10 正弦表 (round(sin(deg) * 1024)) */
static const int16_t ui_sin5_q10[19] = {
    0, 89, 178, 265, 350, 433, 512, 587, 658, 724,
    784, 839, 887, 928, 962, 989, 1008, 1020, 1024
};

static int16_t ui_sin_q10(int32_t deg)
{
    int32_t d = deg % 360;
    uint8_t idx;
    if (d < 0) d += 360;
    if (d <= 90)       { idx = (uint8_t)((d + 2) / 5); if (idx > 18U) idx = 18U; return ui_sin5_q10[idx]; }
    if (d <= 180)      { idx = (uint8_t)((180 - d + 2) / 5); if (idx > 18U) idx = 18U; return ui_sin5_q10[idx]; }
    if (d <= 270)      { idx = (uint8_t)((d - 180 + 2) / 5); if (idx > 18U) idx = 18U; return (int16_t)(-ui_sin5_q10[idx]); }
    idx = (uint8_t)((360 - d + 2) / 5); if (idx > 18U) idx = 18U; return (int16_t)(-ui_sin5_q10[idx]);
}

void OledUi_DrawArc(int16_t cx, int16_t cy, uint8_t r, int16_t start_deg, int16_t end_deg, uint8_t dashed)
{
    int32_t deg;
    int16_t prev_x = 0;
    int16_t prev_y = 0;
    uint8_t first = 1U;
    if (r == 0U)
    {
        OLED_GFX_SetPixel(cx, cy, 1U);
        return;
    }
    if (start_deg > end_deg)
    {
        int16_t t = start_deg;
        start_deg = end_deg;
        end_deg = t;
    }
    if ((int32_t)end_deg - (int32_t)start_deg > 360)
    {
        end_deg = (int16_t)((int32_t)start_deg + 360);
    }
    for (deg = (int32_t)start_deg; deg <= (int32_t)end_deg; deg += 5)
    {
        int16_t cos_q = ui_sin_q10((int32_t)deg + 90);
        int16_t sin_q = ui_sin_q10((int32_t)deg);
        int16_t px = (int16_t)(cx + ((int32_t)r * (int32_t)cos_q + ((cos_q >= 0) ? 512 : -512)) / 1024);
        int16_t py = (int16_t)(cy - ((int32_t)r * (int32_t)sin_q + ((sin_q >= 0) ? 512 : -512)) / 1024);
        if (!first)
        {
            OLED_GFX_DrawLine(prev_x, prev_y, px, py, dashed ? 1U : 0U);
        }
        prev_x = px;
        prev_y = py;
        first = 0U;
    }
}

void OledUi_DrawWaveOverlay(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
                            const uint16_t *samples, uint8_t count, uint16_t y_max, uint8_t dashed)
{
    uint8_t i;
    uint16_t y_plot_bot;
    uint16_t plot_w;
    uint16_t plot_h;
    uint16_t prev_x;
    uint16_t prev_y;

    if (samples == 0 || count < 2U || y_max == 0U || w < 4U || h < 4U) return;

    y_plot_bot = (uint16_t)y + (uint16_t)h - 2U;
    plot_w = (uint16_t)w - 1U;
    plot_h = (uint16_t)h - 2U;
    prev_x = x;
    prev_y = y_plot_bot;

    for (i = 0U; i < count; i++)
    {
        uint32_t v = samples[i];
        uint16_t px;
        uint16_t py;
        if (v > y_max) v = y_max;
        px = (uint16_t)(x + (uint32_t)i * plot_w / (uint32_t)(count - 1U));
        py = (uint16_t)(y_plot_bot - (v * plot_h + y_max / 2U) / y_max);
        if (i > 0U)
        {
            OLED_GFX_DrawLine((int16_t)prev_x, (int16_t)prev_y, (int16_t)px, (int16_t)py, dashed ? 1U : 0U);
        }
        prev_x = px;
        prev_y = py;
    }
}
