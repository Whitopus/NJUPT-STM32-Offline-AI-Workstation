#ifndef __OLED_H
#define __OLED_H

/*
 * OLED原字符库：初始化屏幕，并提供直接写屏的字符显示函数
 * 通过Delay控制通信时序，使用OLED_Font.h字模；延时设置见Config.h
 * main先初始化Delay并等待上电，再调用OLED_Init；OLED_GFX随后复用屏幕和引脚
 * 当前雷达画面由OLED_GFX绘制；原库直接写屏，不会同步图形显存
 */

/*参考来源
 * 沿用江科大“4-1 OLED显示屏”的四针I2C字符库，调整了引脚时序和上电等待
 * 原文件、资料包使用说明与改动说明见README.txt
 */


#include "stm32f10x.h"

/*字模由OLED.c包含OLED_Font.h定义，图形库只引用，不复制*/
extern const uint8_t OLED_F8x16[][16];

void OLED_Init(void);
void OLED_Clear(void);
void OLED_ShowChar(uint8_t Line, uint8_t Column, char Char);
void OLED_ShowString(uint8_t Line, uint8_t Column, char *String);
void OLED_ShowNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length);
void OLED_ShowSignedNum(uint8_t Line, uint8_t Column, int32_t Number, uint8_t Length);
void OLED_ShowHexNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length);
void OLED_ShowBinNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length);

#endif
