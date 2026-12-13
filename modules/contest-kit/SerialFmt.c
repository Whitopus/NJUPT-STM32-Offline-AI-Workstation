#include "SerialFmt.h"
#ifndef HOST_TEST
#include "Serial.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

uint8_t SerialFmt_Printf(const char *fmt, ...)
{
    char buf[128];
    va_list ap;
    int n;

    if (fmt == 0) return 0U;
    va_start(ap, fmt);
    n = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= sizeof(buf)) return 0U;
    return Serial_SendString(buf);
}

uint8_t SerialFmt_SendKeyVal(const char *key, int32_t val)
{
    if (key == 0) return 0U;
    return SerialFmt_Printf("%s=%ld\r\n", key, (long)val);
}

void SerialFmt_SendBytesBlocking(const uint8_t *buf, uint16_t len)
{
    uint16_t i;
    uint32_t timeout;

    if (buf == 0 || len == 0U) return;
    /* 先等待 Serial.c 中断发送队列排空，避免主循环与 USART1_IRQHandler 抢写 DR 导致字节交错 */
    timeout = 2000000U;
    while ((((USART1->CR1 & USART_CR1_TXEIE) != 0U) || ((USART1->SR & USART_FLAG_TC) == 0U)) && (timeout > 0U))
    {
        timeout--;
    }
    for (i = 0U; i < len; i++)
    {
        timeout = 200000U;
        while (((USART1->SR & USART_FLAG_TXE) == 0U) && (timeout > 0U))
        {
            timeout--;
        }
        USART1->DR = (uint16_t)buf[i];
    }
    timeout = 200000U;
    while (((USART1->SR & USART_FLAG_TC) == 0U) && (timeout > 0U))
    {
        timeout--;
    }
}

uint8_t SerialFmt_PrintfBlocking(const char *fmt, ...)
{
    char buf[256];
    va_list ap;
    int n;

    if (fmt == 0) return 0U;
    va_start(ap, fmt);
    n = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= sizeof(buf)) return 0U;
    SerialFmt_SendBytesBlocking((const uint8_t *)buf, (uint16_t)strlen(buf));
    return 1U;
}

uint8_t SerialFmt_SendCsvInt(const int32_t *vals, uint8_t count)
{
    char buf[128];
    size_t pos = 0U;
    uint8_t i;
    int n;

    if (vals == 0 || count == 0U) return 0U;
    for (i = 0U; i < count; i++)
    {
        n = snprintf(buf + pos, sizeof(buf) - pos, (i == 0U) ? "%ld" : ",%ld", (long)vals[i]);
        if (n < 0 || (size_t)n > (sizeof(buf) - pos - 3U)) return 0U;
        pos += (size_t)n;
    }
    buf[pos++] = '\r';
    buf[pos++] = '\n';
    buf[pos] = '\0';
    return Serial_SendString(buf);
}
#endif

uint8_t SerialFmt_CalcSum8(const uint8_t *buf, uint16_t len)
{
    uint16_t i;
    uint8_t sum = 0U;
    if (buf == 0) return 0U;
    for (i = 0U; i < len; i++)
    {
        sum = (uint8_t)(sum + buf[i]);
    }
    return sum;
}

uint8_t SerialFmt_CalcXor8(const uint8_t *buf, uint16_t len)
{
    uint16_t i;
    uint8_t x = 0U;
    if (buf == 0) return 0U;
    for (i = 0U; i < len; i++)
    {
        x ^= buf[i];
    }
    return x;
}
