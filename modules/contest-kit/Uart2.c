#include "Uart2.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#define UART2_TX_SIZE 256U
#define UART2_TX_MASK (UART2_TX_SIZE - 1U)
#define UART2_RX_SIZE 256U
#define UART2_RX_MASK (UART2_RX_SIZE - 1U)

static volatile uint8_t u2_tx_buf[UART2_TX_SIZE];
static volatile uint8_t u2_tx_head = 0U;
static volatile uint8_t u2_tx_tail = 0U;
static uint32_t u2_tx_drop = 0U;

static volatile uint8_t u2_rx_buf[UART2_RX_SIZE];
static volatile uint8_t u2_rx_head = 0U;
static volatile uint8_t u2_rx_tail = 0U;
static volatile uint32_t u2_rx_drop = 0U;

static uint8_t u2_tx_free_bytes(void)
{
    uint8_t head = u2_tx_head;
    return (uint8_t)((u2_tx_tail - head - 1U) & UART2_TX_MASK);
}

static void u2_rx_put(uint8_t byte)
{
    uint8_t next = (uint8_t)((u2_rx_head + 1U) & UART2_RX_MASK);
    if (next == u2_rx_tail)
    {
        u2_rx_drop++;
        return;
    }
    u2_rx_buf[u2_rx_head] = byte;
#ifndef HOST_TEST
    __DMB();
#endif
    u2_rx_head = next;
}

void Uart2_Init(uint32_t baud_rate)
{
#ifndef HOST_TEST
    GPIO_InitTypeDef gpio;
    USART_InitTypeDef usart;
    NVIC_InitTypeDef nvic;

    if (baud_rate < 1200U || baud_rate > 921600U) baud_rate = 9600U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_USART2, ENABLE);

    USART_ITConfig(USART2, USART_IT_TXE, DISABLE);
    USART_ITConfig(USART2, USART_IT_RXNE, DISABLE);
#else
    (void)baud_rate;
#endif
    u2_tx_head = 0U;
    u2_tx_tail = 0U;
    u2_tx_drop = 0U;
    u2_rx_head = 0U;
    u2_rx_tail = 0U;
    u2_rx_drop = 0U;

#ifndef HOST_TEST
    gpio.GPIO_Pin = GPIO_Pin_2;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    gpio.GPIO_Pin = GPIO_Pin_3;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOA, &gpio);

    USART_StructInit(&usart);
    usart.USART_BaudRate = baud_rate;
    usart.USART_Mode = USART_Mode_Tx | USART_Mode_Rx;
    USART_Init(USART2, &usart);
    USART_Cmd(USART2, ENABLE);

    nvic.NVIC_IRQChannel = USART2_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 1;
    nvic.NVIC_IRQChannelSubPriority = 1;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
    USART_ITConfig(USART2, USART_IT_RXNE, ENABLE);
#endif
}

uint8_t Uart2_IsTxBusy(void)
{
    if (u2_tx_head != u2_tx_tail) return 1U;
#ifndef HOST_TEST
    if ((USART2->CR1 & USART_CR1_TXEIE) != 0U) return 1U;
    if ((USART2->SR & USART_SR_TC) == 0U) return 1U;
#endif
    return 0U;
}

void Uart2_FlushTx(uint32_t timeout_ms)
{
#ifndef HOST_TEST
    uint32_t ms;
    uint32_t inner;

    if (timeout_ms == 0U) timeout_ms = 50U;
    for (ms = 0U; ms < timeout_ms; ms++)
    {
        if (!Uart2_IsTxBusy()) return;
        for (inner = 0U; inner < 8000U; inner++)
        {
            if (!Uart2_IsTxBusy()) return;
        }
    }
#else
    (void)timeout_ms;
#endif
}

void Uart2_SetBaudRate(uint32_t baud_rate)
{
#ifndef HOST_TEST
    USART_InitTypeDef usart;

    if (baud_rate < 1200U || baud_rate > 921600U) return;
    Uart2_FlushTx(50U);
    USART_ITConfig(USART2, USART_IT_TXE, DISABLE);
    USART_ITConfig(USART2, USART_IT_RXNE, DISABLE);
    USART_Cmd(USART2, DISABLE);

    u2_tx_head = 0U;
    u2_tx_tail = 0U;
    u2_rx_head = 0U;
    u2_rx_tail = 0U;

    USART_StructInit(&usart);
    usart.USART_BaudRate = baud_rate;
    usart.USART_Mode = USART_Mode_Tx | USART_Mode_Rx;
    USART_Init(USART2, &usart);
    USART_Cmd(USART2, ENABLE);
    USART_ITConfig(USART2, USART_IT_RXNE, ENABLE);
#else
    (void)baud_rate;
#endif
}

uint8_t Uart2_SendBytes(const uint8_t *data, uint16_t len)
{
    uint8_t head;
    uint16_t i;

    if (data == 0)
    {
        u2_tx_drop++;
        return 0U;
    }
    if (len == 0U) return 1U;
    if (len > u2_tx_free_bytes())
    {
        u2_tx_drop++;
        return 0U;
    }

    head = u2_tx_head;
    for (i = 0U; i < len; i++)
    {
        u2_tx_buf[head] = data[i];
        head = (uint8_t)((head + 1U) & UART2_TX_MASK);
    }
#ifndef HOST_TEST
    __DMB();
#endif
    u2_tx_head = head;
#ifndef HOST_TEST
    USART_ITConfig(USART2, USART_IT_TXE, ENABLE);
#endif
    return 1U;
}

uint8_t Uart2_SendString(const char *str)
{
    uint16_t len;

    if (str == 0)
    {
        u2_tx_drop++;
        return 0U;
    }
    for (len = 0U; len < UART2_TX_SIZE; len++)
    {
        if (str[len] == '\0') break;
    }
    return Uart2_SendBytes((const uint8_t *)str, len);
}

uint8_t Uart2_Printf(const char *fmt, ...)
{
    char buf[128];
    va_list ap;
    int n;

    if (fmt == 0) return 0U;
    va_start(ap, fmt);
    n = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= sizeof(buf)) return 0U;
    return Uart2_SendString(buf);
}

uint8_t Uart2_GetRxByte(uint8_t *out_byte)
{
    uint8_t tail;

    if (out_byte == 0 || u2_rx_tail == u2_rx_head) return 0U;
    tail = u2_rx_tail;
    *out_byte = u2_rx_buf[tail];
#ifndef HOST_TEST
    __DMB();
#endif
    u2_rx_tail = (uint8_t)((tail + 1U) & UART2_RX_MASK);
    return 1U;
}

uint16_t Uart2_RxAvailable(void)
{
    return (uint16_t)((uint8_t)(u2_rx_head - u2_rx_tail) & UART2_RX_MASK);
}

uint32_t Uart2_GetDropCount(void)
{
    return u2_tx_drop;
}

uint32_t Uart2_GetRxDropCount(void)
{
    return u2_rx_drop;
}

void Uart2_IRQHandler(void)
{
#ifndef HOST_TEST
    uint32_t status = USART2->SR;
    uint8_t byte;

    if (status & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE | USART_SR_NE))
    {
        byte = (uint8_t)USART_ReceiveData(USART2);
        if (status & (USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE))
        {
            u2_rx_drop++;
        }
        else
        {
            u2_rx_put(byte);
        }
    }
    if (USART_GetITStatus(USART2, USART_IT_TXE) != RESET)
    {
        uint8_t tail = u2_tx_tail;
        if (tail == u2_tx_head)
        {
            USART_ITConfig(USART2, USART_IT_TXE, DISABLE);
        }
        else
        {
            USART_SendData(USART2, u2_tx_buf[tail]);
            u2_tx_tail = (uint8_t)((tail + 1U) & UART2_TX_MASK);
        }
    }
#endif
}

#ifdef HOST_TEST
void Uart2_TestFeedRx(uint8_t byte)
{
    u2_rx_put(byte);
}

uint8_t Uart2_TestPopTx(uint8_t *out_byte)
{
    uint8_t tail;
    if (out_byte == 0 || u2_tx_tail == u2_tx_head) return 0U;
    tail = u2_tx_tail;
    *out_byte = u2_tx_buf[tail];
    u2_tx_tail = (uint8_t)((tail + 1U) & UART2_TX_MASK);
    return 1U;
}
#endif
