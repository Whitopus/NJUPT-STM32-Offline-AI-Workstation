#ifndef __OLED_GFX_H
#define __OLED_GFX_H

/*
 * 图形显示：先在显存中画图，再按页发送到OLED
 * 通过Delay控制通信时序，复用OLED_Init配置好的PB8/PB9和原库字模
 * main先完成Delay_Init和OLED_Init，RadarApp再初始化显存、绘图并分页发送
 * 通信延时见Config.h；发送期间不能交叉调用原OLED显示函数，原库也不会更新此显存
 */

/*参考来源
 * 复用江科大OLED字模和原库初始化后的引脚，显存绘制、画线和分页发送由本工程另行实现
 * 原字符库对照见README.txt，不把本模块当作江科大原库
 */

#include "stm32f10x.h"

void OLED_GFX_Init(void);
void OLED_GFX_Clear(void);
void OLED_GFX_SetPixel(int16_t X, int16_t Y, uint8_t Color);
void OLED_GFX_DrawLine(int16_t X0, int16_t Y0, int16_t X1, int16_t Y1, uint8_t Dotted);
void OLED_GFX_FillDot(int16_t X, int16_t Y);
void OLED_GFX_ShowChar(uint8_t X, uint8_t Y, char Char);
void OLED_GFX_ShowString(uint8_t X, uint8_t Y, const char *String);
void OLED_GFX_SendPage(uint8_t Page);

#endif
