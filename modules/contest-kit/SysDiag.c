#include "SysDiag.h"

static uint32_t diag_last_ms = 0U;
static uint8_t diag_led_on = 0U;

static void diag_uart_putc(char c)
{
    uint32_t timeout = 200000U;
    while (((USART1->SR & USART_FLAG_TXE) == 0U) && (timeout > 0U))
    {
        timeout--;
    }
    USART1->DR = (uint16_t)((uint8_t)c);
}

static void diag_uart_puts(const char *s)
{
    while (*s != '\0')
    {
        diag_uart_putc(*s++);
    }
}

static void diag_uart_hex32(uint32_t val)
{
    static const char hex[] = "0123456789ABCDEF";
    int8_t i;
    diag_uart_puts("0x");
    for (i = 28; i >= 0; i -= 4)
    {
        diag_uart_putc(hex[(val >> (uint8_t)i) & 0x0FU]);
    }
}

void SysDiag_HeartbeatInit(void)
{
    GPIO_InitTypeDef gpio;
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);
    gpio.GPIO_Pin = GPIO_Pin_13;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOC, &gpio);
    GPIO_SetBits(GPIOC, GPIO_Pin_13);
    diag_led_on = 0U;
    diag_last_ms = 0U;
}

void SysDiag_HeartbeatService(uint32_t now_ms, uint32_t period_ms)
{
    if (period_ms == 0U)
    {
        return;
    }
    if ((uint32_t)(now_ms - diag_last_ms) >= period_ms)
    {
        diag_last_ms = now_ms;
        if (diag_led_on == 0U)
        {
            GPIO_ResetBits(GPIOC, GPIO_Pin_13);
            diag_led_on = 1U;
        }
        else
        {
            GPIO_SetBits(GPIOC, GPIO_Pin_13);
            diag_led_on = 0U;
        }
    }
}

uint32_t SysDiag_ReadIdCode(void)
{
    return DBGMCU->IDCODE;
}

void SysDiag_PrintFault(const uint32_t *stack)
{
    if (stack == 0)
    {
        diag_uart_puts("HARDFAULT\r\n");
        return;
    }
    diag_uart_puts("HARDFAULT PC=");
    diag_uart_hex32(stack[6]);
    diag_uart_puts(" LR=");
    diag_uart_hex32(stack[5]);
    diag_uart_puts(" PSR=");
    diag_uart_hex32(stack[7]);
    diag_uart_puts("\r\n");
}

uint8_t SysDiag_ClockIsHsePll(void)
{
    uint32_t cfgr = RCC->CFGR;
    if ((cfgr & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) return 0U;
    if ((RCC->CR & RCC_CR_HSERDY) == 0U) return 0U;
    if ((cfgr & RCC_CFGR_PLLSRC) == 0U) return 0U;
    return 1U;
}

uint8_t SysDiag_DwtRunning(void)
{
    uint32_t c1;
    uint32_t c2;
    if ((CoreDebug->DEMCR & CoreDebug_DEMCR_TRCENA_Msk) == 0U) return 0U;
    if ((*(volatile uint32_t *)0xE0001000 & 1U) == 0U) return 0U;
    c1 = *(volatile uint32_t *)0xE0001004;
    __nop();
    __nop();
    c2 = *(volatile uint32_t *)0xE0001004;
    return (c1 != c2) ? 1U : 0U;
}

void SysDiag_ReportBoot(void)
{
    diag_uart_puts("BOOT CLK=");
    diag_uart_puts(SysDiag_ClockIsHsePll() ? "HSE_PLL" : "HSI_FALLBACK!");
    diag_uart_puts(" DWT=");
    diag_uart_puts(SysDiag_DwtRunning() ? "OK" : "OFF!");
    diag_uart_puts(" ID=");
    diag_uart_hex32(SysDiag_ReadIdCode());
    diag_uart_puts("\r\n");
}

