#include "stm32f10x.h"                  // Device header
#include "OLED.h"
#include "OLED_Font.h"
#include "Delay.h"
#include "Config.h"

/*原库这两个宏只调用GPIO_WriteBit，函数调用本身也把软件I2C拖慢了
  本机曾在-O2下屏幕全黑但串口正常，改成-O0后正常，因此这里显式等2us
  与原库相比，时序处理只改下面两个宏；文件还整理过排版和说明*/
/*把"改电平、等一下"绑成一条语句，不然写在 if 后面时只跟住第一句，
  延时那句会漏出去，总是执行*/
#define OLED_W_SCL(x)											\
	do															\
	{															\
		GPIO_WriteBit(GPIOB, GPIO_Pin_8, (BitAction)(x));		\
		Delay_us(OLED_IO_DELAY_US);								\
	} while (0)

#define OLED_W_SDA(x)											\
	do															\
	{															\
		GPIO_WriteBit(GPIOB, GPIO_Pin_9, (BitAction)(x));		\
		Delay_us(OLED_IO_DELAY_US);								\
	} while (0)

/**
  * 函    数：OLED引脚初始化
  * 参    数：无
  * 返 回 值：无
  * 注意事项：PB8/PB9开漏输出，调用前先初始化DWT延时
  */
void OLED_I2C_Init(void)
{
	RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);

	GPIO_InitTypeDef GPIO_InitStructure;
	GPIO_InitStructure.GPIO_Mode = GPIO_Mode_Out_OD;
	GPIO_InitStructure.GPIO_Speed = GPIO_Speed_50MHz;
	GPIO_InitStructure.GPIO_Pin = GPIO_Pin_8;
	GPIO_Init(GPIOB, &GPIO_InitStructure);
	GPIO_InitStructure.GPIO_Pin = GPIO_Pin_9;
	GPIO_Init(GPIOB, &GPIO_InitStructure);

	OLED_W_SCL(1);
	OLED_W_SDA(1);
}

/**
  * 函    数：I2C开始
  * 参    数：无
  * 返 回 值：无
  * 注意事项：仅在主循环调用，不与OLED_GFX交叉发送
  */
void OLED_I2C_Start(void)
{
	OLED_W_SDA(1);
	OLED_W_SCL(1);
	OLED_W_SDA(0);
	OLED_W_SCL(0);
}

/**
  * 函    数：I2C停止
  * 参    数：无
  * 返 回 值：无
  * 注意事项：仅在主循环调用，不与OLED_GFX交叉发送
  */
void OLED_I2C_Stop(void)
{
	OLED_W_SDA(0);
	OLED_W_SCL(1);
	OLED_W_SDA(1);
}

/**
  * 函    数：I2C发送一个字节
  * 参    数：Byte 要发送的一个字节
  * 返 回 值：无
  * 注意事项：仅在主循环调用，不与OLED_GFX交叉发送
  */
void OLED_I2C_SendByte(uint8_t Byte)
{
	uint8_t i;
	for (i = 0; i < 8; i ++)
	{
		OLED_W_SDA((Byte & (0x80 >> i)) != 0);
		OLED_W_SCL(1);
		OLED_W_SCL(0);
	}
	OLED_W_SCL(1);	//额外的一个时钟，不处理应答信号
	OLED_W_SCL(0);
}

/**
  * 函    数：OLED写命令
  * 参    数：Command 要写入的命令
  * 返 回 值：无
  * 注意事项：仅在主循环调用，不与OLED_GFX交叉发送
  */
void OLED_WriteCommand(uint8_t Command)
{
	OLED_I2C_Start();
	OLED_I2C_SendByte(0x78);	//从机地址
	OLED_I2C_SendByte(0x00);	//写命令
	OLED_I2C_SendByte(Command);
	OLED_I2C_Stop();
}

/**
  * 函    数：OLED写数据
  * 参    数：Data 要写入的数据
  * 返 回 值：无
  * 注意事项：仅在主循环调用，不与OLED_GFX交叉发送
  */
void OLED_WriteData(uint8_t Data)
{
	OLED_I2C_Start();
	OLED_I2C_SendByte(0x78);	//从机地址
	OLED_I2C_SendByte(0x40);	//写数据
	OLED_I2C_SendByte(Data);
	OLED_I2C_Stop();
}

/**
  * 函    数：OLED设置光标位置
  * 参    数：Y 以左上角为原点，向下方向的坐标，范围：0~7
  * 参    数：X 以左上角为原点，向右方向的坐标，范围：0~127
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_SetCursor(uint8_t Y, uint8_t X)
{
	OLED_WriteCommand(0xB0 | Y);					//设置Y位置
	OLED_WriteCommand(0x10 | ((X & 0xF0) >> 4));	//设置X位置高4位
	OLED_WriteCommand(0x00 | (X & 0x0F));			//设置X位置低4位
}

/**
  * 函    数：OLED清屏
  * 参    数：无
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_Clear(void)
{
	uint8_t i, j;
	for (j = 0; j < 8; j ++)
	{
		OLED_SetCursor(j, 0);
		for(i = 0; i < 128; i ++)
		{
			OLED_WriteData(0x00);
		}
	}
}

/**
  * 函    数：OLED显示一个字符
  * 参    数：Line 行位置，范围：1~4
  * 参    数：Column 列位置，范围：1~16
  * 参    数：Char 要显示的一个字符，范围：ASCII可见字符
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowChar(uint8_t Line, uint8_t Column, char Char)
{
	uint8_t i;
	OLED_SetCursor((Line - 1) * 2, (Column - 1) * 8);		//设置光标位置在上半部分
	for (i = 0; i < 8; i ++)
	{
		OLED_WriteData(OLED_F8x16[Char - ' '][i]);			//显示上半部分内容
	}
	OLED_SetCursor((Line - 1) * 2 + 1, (Column - 1) * 8);	//设置光标位置在下半部分
	for (i = 0; i < 8; i ++)
	{
		OLED_WriteData(OLED_F8x16[Char - ' '][i + 8]);		//显示下半部分内容
	}
}

/**
  * 函    数：OLED显示字符串
  * 参    数：Line 起始行位置，范围：1~4
  * 参    数：Column 起始列位置，范围：1~16
  * 参    数：String 要显示的字符串，范围：ASCII可见字符
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowString(uint8_t Line, uint8_t Column, char *String)
{
	uint8_t i;
	for (i = 0; String[i] != '\0'; i ++)
	{
		OLED_ShowChar(Line, Column + i, String[i]);
	}
}

/**
  * 函    数：OLED次方函数
  * 参    数：X 底数
  * 参    数：Y 指数
  * 返 回 值：返回值等于X的Y次方
  * 注意事项：用于数字显示的整数位提取
  */
uint32_t OLED_Pow(uint32_t X, uint32_t Y)
{
	uint32_t Result = 1;
	while (Y --)
	{
		Result *= X;
	}
	return Result;
}

/**
  * 函    数：OLED显示数字（十进制，正数）
  * 参    数：Line 起始行位置，范围：1~4
  * 参    数：Column 起始列位置，范围：1~16
  * 参    数：Number 要显示的数字，范围：0~4294967295
  * 参    数：Length 要显示数字的长度，范围：1~10
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
	uint8_t i;
	for (i = 0; i < Length; i ++)
	{
		OLED_ShowChar(Line, Column + i, Number / OLED_Pow(10, Length - i - 1) % 10 + '0');
	}
}

/**
  * 函    数：OLED显示数字（十进制，带符号数）
  * 参    数：Line 起始行位置，范围：1~4
  * 参    数：Column 起始列位置，范围：1~16
  * 参    数：Number 要显示的数字，范围：-2147483648~2147483647
  * 参    数：Length 要显示数字的长度，范围：1~10
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowSignedNum(uint8_t Line, uint8_t Column, int32_t Number, uint8_t Length)
{
	uint8_t i;
	uint32_t Number1;
	if (Number >= 0)
	{
		OLED_ShowChar(Line, Column, '+');
		Number1 = Number;
	}
	else
	{
		OLED_ShowChar(Line, Column, '-');
		Number1 = -Number;
	}
	for (i = 0; i < Length; i ++)
	{
		OLED_ShowChar(Line, Column + i + 1, Number1 / OLED_Pow(10, Length - i - 1) % 10 + '0');
	}
}

/**
  * 函    数：OLED显示数字（十六进制，正数）
  * 参    数：Line 起始行位置，范围：1~4
  * 参    数：Column 起始列位置，范围：1~16
  * 参    数：Number 要显示的数字，范围：0~0xFFFFFFFF
  * 参    数：Length 要显示数字的长度，范围：1~8
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowHexNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
	uint8_t i, SingleNumber;
	for (i = 0; i < Length; i ++)
	{
		SingleNumber = Number / OLED_Pow(16, Length - i - 1) % 16;
		if (SingleNumber < 10)
		{
			OLED_ShowChar(Line, Column + i, SingleNumber + '0');
		}
		else
		{
			OLED_ShowChar(Line, Column + i, SingleNumber - 10 + 'A');
		}
	}
}

/**
  * 函    数：OLED显示数字（二进制，正数）
  * 参    数：Line 起始行位置，范围：1~4
  * 参    数：Column 起始列位置，范围：1~16
  * 参    数：Number 要显示的数字，范围：0~1111 1111 1111 1111
  * 参    数：Length 要显示数字的长度，范围：1~16
  * 返 回 值：无
  * 注意事项：沿用字符库接口；雷达运行画面由OLED_GFX模块绘制
  */
void OLED_ShowBinNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
	uint8_t i;
	for (i = 0; i < Length; i ++)
	{
		OLED_ShowChar(Line, Column + i, Number / OLED_Pow(2, Length - i - 1) % 2 + '0');
	}
}

/**
  * 函    数：OLED初始化
  * 参    数：无
  * 返 回 值：无
  * 注意事项：调用前先完成Delay_Init，软件I2C使用DWT延时
  */
void OLED_Init(void)
{
	/*main已用Delay_ms完成上电等待，这里不再使用空循环延时*/
	OLED_I2C_Init();	//端口初始化

	OLED_WriteCommand(0xAE);	//关闭显示

	OLED_WriteCommand(0xD5);	//设置显示时钟分频比/振荡器频率
	OLED_WriteCommand(0x80);

	OLED_WriteCommand(0xA8);	//设置多路复用率
	OLED_WriteCommand(0x3F);

	OLED_WriteCommand(0xD3);	//设置显示偏移
	OLED_WriteCommand(0x00);

	OLED_WriteCommand(0x40);	//设置显示开始行

	OLED_WriteCommand(0xA1);	//设置左右方向，0xA1正常 0xA0左右反置

	OLED_WriteCommand(0xC8);	//设置上下方向，0xC8正常 0xC0上下反置

	OLED_WriteCommand(0xDA);	//设置COM引脚硬件配置
	OLED_WriteCommand(0x12);

	OLED_WriteCommand(0x81);	//设置对比度控制
	OLED_WriteCommand(0xCF);

	OLED_WriteCommand(0xD9);	//设置预充电周期
	OLED_WriteCommand(0xF1);

	OLED_WriteCommand(0xDB);	//设置VCOMH取消选择级别
	OLED_WriteCommand(0x30);

	OLED_WriteCommand(0xA4);	//设置整个显示打开/关闭

	OLED_WriteCommand(0xA6);	//设置正常/倒转显示

	OLED_WriteCommand(0x8D);	//设置充电泵
	OLED_WriteCommand(0x14);

	OLED_WriteCommand(0xAF);	//开启显示

	OLED_Clear();	//OLED清屏
}
