#ifndef __KEY_MATRIX_H
#define __KEY_MATRIX_H

#ifdef HOST_TEST
#include <stdint.h>
typedef void GPIO_TypeDef;
#else
#include "stm32f10x.h"
#endif

typedef struct {
    GPIO_TypeDef *port;
    uint16_t pin;
} KeyMatrixPin;

/**
  * 函    数：初始化 QYF-JP02 4x4 矩阵键盘（R1~R4 开漏输出防多键短路，C1~C4 内部上拉输入）
  */
void KeyMatrix_Init(const KeyMatrixPin rows[4], const KeyMatrixPin cols[4]);

/**
  * 函    数：逐脚注册行线 (row=0..3) 为开漏输出（便于 stm32_hw_audit 静态查重）
  */
void KeyMatrix_SetRowPin(uint8_t row_0_to_3, GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：逐脚注册列线 (col=0..3) 为上拉输入（便于 stm32_hw_audit 静态查重）
  */
void KeyMatrix_SetColPin(uint8_t col_0_to_3, GPIO_TypeDef *port, uint16_t pin);

/**
  * 函    数：自定义 16 键字符映射表（默认 "123A456B789C*0#D"）
  */
void KeyMatrix_SetKeyMap(const char map[16]);

/**
  * 函    数：将键号 1..16 转换为字符（越界返回 '\0'）
  */
char KeyMatrix_KeyToChar(uint8_t key_1_to_16);

/**
  * 函    数：纯状态机消抖入口（20ms 消抖 + uint32_t 回绕安全 + 单次按下边沿返回 1..16）
  */
uint8_t KeyMatrix_FeedRaw(uint8_t raw_key, uint32_t now_ms);

/**
  * 函    数：硬件扫描 4x4 矩阵（单键返回 1..16，无键或多键冲突返回 0）
  */
uint8_t KeyMatrix_ScanRaw(void);

/**
  * 函    数：非阻塞轮询矩阵键盘，返回新按下的键号 1..16（无新事件返回 0）
  */
uint8_t KeyMatrix_PollKey(uint32_t now_ms);

/**
  * 函    数：非阻塞轮询矩阵键盘，返回新按下的字符（无新事件返回 '\0'）
  */
/* @usage PollChar/PollKey 每轮二选一；GetHeldChar 只读按住态，松开回零。 */
char KeyMatrix_PollChar(uint32_t now_ms);

/**
  * 函    数：只读返回当前消抖后稳定按住的键号 1..16（松手返回 0，适合电子琴试奏按住发声/松手静音）
  */
uint8_t KeyMatrix_GetHeldKey(void);

/**
  * 函    数：只读返回当前消抖后稳定按住的字符（松手返回 '\0'）
  */
char KeyMatrix_GetHeldChar(void);

#endif
