#include "stm32f10x.h"
#include "Tick.h"
#include "Serial.h"
#include "OLED.h"
#include "OLED_GFX.h"
#include "Delay.h"
#include "Capture.h"
#include "TitleFont.h"
#include <stdio.h>
#include <string.h>

#define RGB_RED GPIO_Pin_0
#define RGB_GREEN GPIO_Pin_1
#define RGB_BLUE GPIO_Pin_5
#define RGB_ALL (RGB_RED | RGB_GREEN | RGB_BLUE)
#define KEY_PIN GPIO_Pin_7
#define VREF_MV 3300U

typedef enum { MODE_GPIO, MODE_PWM, MODE_ADC } Mode;
static Mode mode = MODE_GPIO;
static uint32_t timer_hz;
static uint32_t counter_start;
static uint16_t color_ms = 1000;
static uint32_t color_start;
static uint8_t color_index;
static uint32_t pwm_hz = 1500;
static uint8_t pwm_duty = 50;
static uint8_t counting;
static uint8_t brightness_visible = 1;
static uint8_t adc_ready, capture_busy;
static uint32_t capture_start, capture_next;
static const uint16_t tone_hz[] = {131, 147, 166, 175, 196, 220, 247};
static uint8_t notes[7], notes_valid;
static uint32_t last_note_tick = UINT32_MAX;
static uint8_t paint;
static uint8_t next_page = 8;
static uint32_t last_display;
static CaptureStats latest;
void PhaseSync_Init(void);
void PhaseSync_Service(uint8_t active);
static uint8_t capture_valid;
static uint32_t prev_rx_drops;

static void Pins_Init(void)
{
    GPIO_InitTypeDef pin;
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_GPIOB, ENABLE);
    GPIO_ResetBits(GPIOB, RGB_ALL);
    pin.GPIO_Pin = RGB_ALL;
    pin.GPIO_Mode = GPIO_Mode_Out_PP;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOB, &pin);
    pin.GPIO_Pin = KEY_PIN;
    pin.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOA, &pin);
    pin.GPIO_Pin = GPIO_Pin_0;
    pin.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &pin);
    pin.GPIO_Pin = GPIO_Pin_6;
    GPIO_Init(GPIOB, &pin);
}

static void PWM_Set(TIM_TypeDef *timer, uint32_t hz, uint8_t duty)
{
    uint32_t divisor = (timer_hz + hz * 65536U - 1U) / (hz * 65536U);
    uint32_t period = (timer_hz + hz * divisor / 2U) / (hz * divisor);
    TIM_Cmd(timer, DISABLE);
    TIM_PrescalerConfig(timer, (uint16_t)(divisor - 1), TIM_PSCReloadMode_Update);
    TIM_SetAutoreload(timer, period - 1);
    TIM_SetCompare1(timer, (period * duty + 50U) / 100U);
    TIM_SetCounter(timer, 0);
    TIM_GenerateEvent(timer, TIM_EventSource_Update);
    TIM_Cmd(timer, ENABLE);
}

static void PWM_Init(void)
{
    TIM_OCInitTypeDef output;
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2 | RCC_APB1Periph_TIM4, ENABLE);
    TIM_OCStructInit(&output);
    output.TIM_OCMode = TIM_OCMode_PWM1;
    output.TIM_OutputState = TIM_OutputState_Enable;
    TIM_OC1Init(TIM2, &output);
    TIM_OC1Init(TIM4, &output);
    PWM_Set(TIM2, pwm_hz, pwm_duty);
    PWM_Set(TIM4, 440, 0);
}

static void SetMode(Mode next)
{
    if (mode != next) next_page = 8;
    mode = next;
    paint = 1;
}

static uint8_t ParseScore(const char *line)
{
    uint8_t decoded[7], i;
    if (strlen(line) != 25 || strncmp(line, "YP=<", 4) != 0 || line[24] != '>') return 0;
    for (i = 0; i < 7; i++)
    {
        uint8_t index = (uint8_t)(4 + 3 * i);
        if (line[index] != '0' || line[index + 1] < '1' || line[index + 1] > '7' ||
            (i != 6 && line[index + 2] != ' ')) return 0;
        decoded[i] = (uint8_t)(line[index + 1] - '1');
    }
    memcpy(notes, decoded, sizeof(notes));
    notes_valid = 1;
    last_note_tick = UINT32_MAX;
    return 1;
}

static void Execute(const char *line, uint32_t now)
{
    if (strcmp(line, "GPIO") == 0) SetMode(MODE_GPIO);
    else if (strcmp(line, "PWM") == 0) SetMode(MODE_PWM);
    else if (strcmp(line, "SBQ") == 0) SetMode(MODE_ADC);
    else if (strcmp(line, "START") == 0) { counting = 1; counter_start = now; }
    else if (strcmp(line, "C+") == 0 && color_ms < 2000) color_ms += 100;
    else if (strcmp(line, "C-") == 0 && color_ms > 500) color_ms -= 100;
    else if (strcmp(line, "F+") == 0) pwm_hz = pwm_hz < 1950 ? pwm_hz + 50 : 2000;
    else if (strcmp(line, "F-") == 0) pwm_hz = pwm_hz > 51 ? pwm_hz - 50 : 1;
    else if (strcmp(line, "D+") == 0) { if (pwm_duty < 99) pwm_duty++; }
    else if (strcmp(line, "D-") == 0) { if (pwm_duty > 0) pwm_duty--; }
    else if (!ParseScore(line)) { Serial_SendString("ERR CMD\r\n"); return; }
    if (line[0] == 'F' || line[0] == 'D') PWM_Set(TIM2, pwm_hz, pwm_duty);
    paint = 1;
    Serial_SendString("OK\r\n");
}

static void PollSerial(uint32_t now)
{
    static char line[32];
    static uint8_t length, discard;
    uint8_t value;
    if (Serial_GetRxDropCount() != prev_rx_drops)
    {
        prev_rx_drops = Serial_GetRxDropCount();
        discard = 1;
    }
    while (Serial_GetRxByte(&value))
    {
        if (value == '\r' || value == '\n')
        {
            if (discard) Serial_SendString("ERR FRAME\r\n");
            else if (length) { line[length] = '\0'; Execute(line, now); }
            length = discard = 0;
        }
        else if (value < 32 || value > 126 || length >= sizeof(line) - 1) discard = 1;
        else if (!discard) line[length++] = (char)value;
    }
}

static void PollKey(uint32_t now)
{
    static uint8_t stable, previous;
    static uint32_t changed;
    uint8_t value = GPIO_ReadInputDataBit(GPIOA, KEY_PIN) == Bit_RESET;
    if (value != previous)
    {
        previous = value;
        changed = now;
    }
    if (value != stable && now - changed >= 20)
    {
        stable = value;
        if (stable)
        {
            if (!counting) { counting = 1; counter_start = now; }
            else SetMode((Mode)((mode + 1) % 3));
        }
    }
}

static uint32_t RunGPIO(uint32_t now)
{
    static const uint16_t colors[] = {RGB_RED, RGB_GREEN, RGB_BLUE, RGB_ALL};
    uint32_t elapsed = now - counter_start;
    if (now - color_start >= color_ms)
    {
        uint32_t steps = (now - color_start) / color_ms;
        color_start += steps * color_ms;
        color_index = (uint8_t)((color_index + steps) % 4U);
    }
    if (counting && elapsed >= 71000U)
    {
        counter_start += (elapsed / 71000U) * 71000U;
        elapsed = now - counter_start;
        last_note_tick = UINT32_MAX;
    }
    brightness_visible = !counting || elapsed < 70000 || elapsed % 500 < 250;
    GPIO_ResetBits(GPIOB, RGB_ALL & ~colors[color_index]);
    GPIO_SetBits(GPIOB, colors[color_index]);
    if (counting && notes_valid && last_note_tick != elapsed / 1000U)
    {
        last_note_tick = elapsed / 1000U;
        PWM_Set(TIM4, tone_hz[notes[last_note_tick % 7U]], 50);
    }
    return counting ? (70U - elapsed / 1000U) : 70U;
}

static void PollCapture(uint32_t now)
{
    if (!adc_ready || (!capture_busy && mode != MODE_ADC)) return;
    if (!capture_busy && now - capture_next >= 250)
    {
        Capture_Start();
        capture_start = now;
        capture_busy = 1;
    }
    if (capture_busy)
    {
        uint8_t status = Capture_Poll(&latest);
        if (status || now - capture_start >= 180)
        {
            capture_valid = status == 1;
            capture_busy = 0;
            capture_next = now;
            if (!status)
            {
                Capture_Stop();
                Serial_SendString("ERR ADC TIMEOUT\r\n");
            }
            else if (status == 2) Serial_SendString("ERR DMA\r\n");
        }
    }
}

static void DrawTitle(void)
{
    uint8_t glyph, y, x;
    for (glyph = 0; glyph < TITLE_GLYPH_COUNT; glyph++)
        for (y = 0; y < 16; y++)
            for (x = 0; x < 16; x++)
                if (TitleGlyphs[glyph][y] & (0x8000U >> x))
                    OLED_GFX_SetPixel(glyph * 16U + x, y, 1);
}

static void Draw(uint32_t now, uint32_t seconds)
{
    char row[17];
    uint8_t i;
    if (next_page < 8) return;
    if (!paint && now - last_display < 200) return;
    last_display = now;
    OLED_GFX_Clear();
    if (mode == MODE_GPIO)
    {
        DrawTitle();
        if (brightness_visible)
            sprintf(row, "-%02lu- C=%u.%u   ", (unsigned long)seconds, (unsigned)color_ms / 1000U, (unsigned)color_ms % 1000U / 100U);
        else sprintf(row, "     C=%u.%u   ", (unsigned)color_ms / 1000U, (unsigned)color_ms % 1000U / 100U);
        OLED_GFX_ShowString(0, 16, row);
        if (notes_valid)
        {
            for (i = 0; i < 7; i++) { row[2*i] = (char)('1' + notes[i]); row[2*i+1] = '-'; }
            row[13] = '\0';
            OLED_GFX_ShowString(0, 32, row);
        }
    }
    else if (mode == MODE_PWM)
    {
        OLED_GFX_ShowString(0, 0, "PWM TARGET PA0");
        sprintf(row, "%4luHz  %2u%%   ", (unsigned long)pwm_hz, (unsigned)pwm_duty);
        OLED_GFX_ShowString(0, 16, row);
    }
    else
    {
        static const char * const types[] = {"UNKN", "SQR ", "SINE", "TRI "};
        uint32_t adc_limit = 3000U * 4095U / VREF_MV;
        OLED_GFX_Clear();
        if (capture_valid)
        {
            uint32_t pp = (uint32_t)(latest.max - latest.min) * VREF_MV / 4095 / 10;
            uint32_t mean = (uint32_t)latest.mean * VREF_MV / 4095 / 10;
            unsigned long hz10 = latest.frequency_tenths_hz;
            uint16_t x, y, previous_y = 0;
            sprintf(row, "%s %5lu.%luHz", types[latest.wave], hz10 / 10, hz10 % 10);
            OLED_GFX_ShowString(0, 0, row);
            sprintf(row, "P%lu.%02lu M%lu.%02luV", (unsigned long)(pp / 100),
                    (unsigned long)(pp % 100), (unsigned long)(mean / 100), (unsigned long)(mean % 100));
            OLED_GFX_ShowString(0, 16, row);
            OLED_GFX_DrawLine(4, 32, 4, 63, 0);
            OLED_GFX_DrawLine(4, 63, 127, 63, 0);
            for (x = 0; x < CAPTURE_TRACE_COLUMNS; x++)
            {
                uint32_t sample = latest.trace[x];
                if (sample > adc_limit) sample = adc_limit;
                y = (uint16_t)(62U - 30U * sample / adc_limit);
                if (x) OLED_GFX_DrawLine(x + 5, previous_y, x + 6, y, 0);
                previous_y = y;
            }
        }
        else
        {
            OLED_GFX_ShowString(0, 0, "ADC PA4 20kS/s");
            OLED_GFX_ShowString(0, 16, adc_ready ? "WAIT CAPTURE" : "ADC INIT ERROR");
        }
    }
    next_page = 0;
    paint = 0;
}

int main(void)
{
    RCC_ClocksTypeDef clocks;
    SystemCoreClockUpdate();
    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);
    Tick_Init();
    RCC_GetClocksFreq(&clocks);
    timer_hz = clocks.PCLK1_Frequency == clocks.HCLK_Frequency ? clocks.PCLK1_Frequency : 2U * clocks.PCLK1_Frequency;
    Pins_Init();
    Serial_Init();
    PWM_Init();
    Delay_Init();
    Delay_ms(50);
    OLED_Init();
    OLED_GFX_Init();
    adc_ready = Capture_Init(timer_hz);
    PhaseSync_Init();
    paint = 1;
    Serial_SendString("STM32 READY. GPIO PWM SBQ START YP=<01 02 03 04 05 06 07>\r\n");
    for (;;)
    {
        uint32_t now = Tick_GetMs(), seconds;
        PollSerial(now);
        PollKey(now);
        seconds = RunGPIO(now);
        PhaseSync_Service(mode == MODE_ADC);
        PollCapture(now);
        Draw(now, seconds);
        if (next_page < 8) OLED_GFX_SendPage(next_page++);
    }
}
