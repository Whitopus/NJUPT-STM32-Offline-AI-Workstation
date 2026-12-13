#include "stm32f10x.h"                  // Device header
#include "OLED_GFX.h"
#include "OLED.h"
#include "Delay.h"
#include "Config.h"

#if OLED_GFX_DELAY_US < 2
#error OLED graphics bus delay must be at least 2us
#endif

static uint8_t OLED_GFX_Buffer[8][128];	//单帧显存，8页，每页128字节

/*GPIO_WriteBit每次都有函数调用和分支，刷一页要调用几千次，所以这里直写BSRR/BRR
  PB8/PB9的开漏模式已由OLED_Init配好，这里只复用引脚，高电平表示释放总线
  一次I2C传输中不能让原字符库和图形库交叉操作这对引脚，否则时序会被打乱*/
#define GFX_SCL_HIGH()	(GPIOB->BSRR = GPIO_Pin_8)
#define GFX_SCL_LOW()	(GPIOB->BRR = GPIO_Pin_8)
#define GFX_SDA_HIGH()	(GPIOB->BSRR = GPIO_Pin_9)
#define GFX_SDA_LOW()	(GPIOB->BRR = GPIO_Pin_9)

/**
  * 函    数：产生I2C开始条件
  * 参    数：无
  * 返 回 值：无
  * 注意事项：只由主循环图形发送调用，不与原字符库交叉发送
  */
static void OLED_GFX_I2C_Start(void)
{
	GFX_SDA_HIGH();
	GFX_SCL_HIGH();
	Delay_us(OLED_GFX_DELAY_US);
	GFX_SDA_LOW();
	Delay_us(OLED_GFX_DELAY_US);
	GFX_SCL_LOW();
	Delay_us(1);
}

/**
  * 函    数：产生I2C停止条件
  * 参    数：无
  * 返 回 值：无
  * 注意事项：末尾等待同时提供下一次传输的总线空闲时间
  */
static void OLED_GFX_I2C_Stop(void)
{
	GFX_SDA_LOW();
	Delay_us(OLED_GFX_DELAY_US);
	GFX_SCL_HIGH();
	Delay_us(OLED_GFX_DELAY_US);
	GFX_SDA_HIGH();
	Delay_us(OLED_GFX_DELAY_US);
}

/**
  * 函    数：发送一个图形总线字节
  * 参    数：Byte 待发送数据
  * 返 回 值：无
  * 注意事项：低电平分保持/建立两段等待，第九时钟释放SDA，不检查ACK
  */
static void OLED_GFX_SendByte(uint8_t Byte)
{
	uint8_t i;

	for (i = 0; i < 8; i ++)
	{
		if ((Byte & 0x80) != 0)
		{
			GFX_SDA_HIGH();
		}
		else
		{
			GFX_SDA_LOW();
		}
		Delay_us(OLED_GFX_DELAY_US - 1);
		GFX_SCL_HIGH();
		Delay_us(OLED_GFX_DELAY_US);
		GFX_SCL_LOW();
		Delay_us(1);
		Byte <<= 1;
	}
	GFX_SDA_HIGH();
	Delay_us(OLED_GFX_DELAY_US - 1);
	GFX_SCL_HIGH();
	Delay_us(OLED_GFX_DELAY_US);
	GFX_SCL_LOW();
	Delay_us(1);
}

/**
  * 函    数：准备图形显存和页寻址模式
  * 参    数：无
  * 返 回 值：无
  * 注意事项：先调用原OLED_Init，复用其供电等待、控制器和GPIO初始化
  */
void OLED_GFX_Init(void)
{
	OLED_GFX_Clear();
	OLED_GFX_I2C_Start();
	OLED_GFX_SendByte(0x78);
	OLED_GFX_SendByte(0x00);
	OLED_GFX_SendByte(0x20);
	OLED_GFX_SendByte(0x02);
	OLED_GFX_I2C_Stop();
}

/**
  * 函    数：清空单帧显存
  * 参    数：无
  * 返 回 值：无
  * 注意事项：只在重建帧时调用，正在发送八页时不改显存
  */
void OLED_GFX_Clear(void)
{
	uint8_t Page, X;

	for (Page = 0; Page < 8; Page ++)
	{
		for (X = 0; X < 128; X ++)
		{
			OLED_GFX_Buffer[Page][X] = 0;
		}
	}
}

/**
  * 函    数：设置一个像素
  * 参    数：X/Y 屏幕坐标
  * 参    数：Color 0清除、非0点亮
  * 返 回 值：无
  * 注意事项：越界坐标忽略，不访问显存外的数据
  */
void OLED_GFX_SetPixel(int16_t X, int16_t Y, uint8_t Color)
{
	uint8_t Mask;

	if (X < 0 || X >= 128 || Y < 0 || Y >= 64)
	{
		return;
	}
	/*一页有8行：Y/8是页号，Y%8是页内位置；例如Y=10就在第1页的第2位*/
	Mask = 1U << (Y % 8);
	if (Color != 0)
	{
		OLED_GFX_Buffer[Y / 8][X] |= Mask;
	}
	else
	{
		OLED_GFX_Buffer[Y / 8][X] &= (uint8_t)~Mask;
	}
}

/**
  * 函    数：Bresenham整数画线
  * 参    数：X0/Y0 起点
  * 参    数：X1/Y1 终点
  * 参    数：Dotted 非0隔点绘制
  * 返 回 值：无
  * 注意事项：每次走一个像素，用累计误差决定是否也要往另一个方向走
  *           这样不用逐点算斜率；越界的点交给SetPixel忽略
  */
void OLED_GFX_DrawLine(int16_t X0, int16_t Y0, int16_t X1, int16_t Y1, uint8_t Dotted)
{
	int16_t Dx, Dy, Sx, Sy, Error, DoubleError;
	uint8_t Step;

	/*Dx/Dy是横向和纵向总共要走的格数，取绝对值，不带方向*/
	Dx = (X1 >= X0) ? X1 - X0 : X0 - X1;
	Dy = (Y1 >= Y0) ? Y1 - Y0 : Y0 - Y1;

	/*Sx/Sy只管方向：朝终点每次加1或减1*/
	Sx = (X0 < X1) ? 1 : -1;
	Sy = (Y0 < Y1) ? 1 : -1;
	Error = Dx - Dy;	//整数误差初值；横走减Dy，纵走加Dx，避免逐点计算斜率
	Step = 0;			//虚线按走过的步数隔点显示
	while (1)
	{
		if (Dotted == 0 || Step % 2 == 0)	//虚线只画偶数步，画一个点、空一个点
		{
			OLED_GFX_SetPixel(X0, Y0, 1);
		}
		if (X0 == X1 && Y0 == Y1)
		{
			break;
		}
		/*两次判断共用本轮开始时的误差，第一步走完后不要重新计算DoubleError*/
		DoubleError = Error * 2;
		if (DoubleError > -Dy)	//误差允许横向前进一格，之后减Dy补偿
		{
			Error -= Dy;
			X0 += Sx;
		}
		/*这里仍用if：同一步可能X、Y都要走，改成else if就走不出正确的斜线*/
		if (DoubleError < Dx)	//误差允许纵向前进一格，之后加Dx补偿
		{
			Error += Dx;
			Y0 += Sy;
		}
		Step ++;
	}
}

/**
  * 函    数：绘制近障碍物实心标记
  * 参    数：X/Y 标记中心
  * 返 回 值：无
  * 注意事项：3乘3实心点，靠近屏幕边界时自动裁剪
  */
void OLED_GFX_FillDot(int16_t X, int16_t Y)
{
	int16_t i, j;

	for (i = -1; i <= 1; i ++)
	{
		for (j = -1; j <= 1; j ++)
		{
			OLED_GFX_SetPixel(X + i, Y + j, 1);
		}
	}
}

/**
  * 函    数：把原库8乘16字模写入显存
  * 参    数：X/Y 左上坐标
  * 参    数：Char ASCII字符
  * 返 回 值：无
  * 注意事项：Y按8像素页对齐，原库字模只引用一次，不复制字库
  */
void OLED_GFX_ShowChar(uint8_t X, uint8_t Y, char Char)
{
	uint8_t i;

	if (X > 120 || Y > 48 || (Y % 8) != 0 || Char < ' ' || Char > '~')
	{
		return;
	}
	/*8×16字模分上下两页，各8行；两页写到同一列，才是一个完整字符*/
	for (i = 0; i < 8; i ++)
	{
		OLED_GFX_Buffer[Y / 8][X + i] = OLED_F8x16[Char - ' '][i];
		OLED_GFX_Buffer[(Y / 8) + 1][X + i] = OLED_F8x16[Char - ' '][i + 8];
	}
}

/**
  * 函    数：绘制页对齐字符串
  * 参    数：X/Y 左上坐标
  * 参    数：String 有效字符串地址
  * 返 回 值：无
  * 注意事项：超出右边界时停止，不折行
  */
void OLED_GFX_ShowString(uint8_t X, uint8_t Y, const char *String)
{
	while (*String != '\0' && X <= 120)
	{
		OLED_GFX_ShowChar(X, Y, *String);
		String ++;
		X += 8;
	}
}

/**
  * 函    数：连续发送一页128字节
  * 参    数：Page 页号0至7
  * 返 回 值：无
  * 注意事项：每次只发一页，期间允许捕获/节拍/串口中断
  */
void OLED_GFX_SendPage(uint8_t Page)
{
	uint8_t i;

	if (Page >= 8)
	{
		return;
	}
	OLED_GFX_I2C_Start();
	OLED_GFX_SendByte(0x78);
	OLED_GFX_SendByte(0x00);

	/*设置页地址与列地址*/
	OLED_GFX_SendByte(0xB0 | Page);
	OLED_GFX_SendByte(0x00);
	OLED_GFX_SendByte(0x10);
	OLED_GFX_I2C_Stop();
	OLED_GFX_I2C_Start();
	OLED_GFX_SendByte(0x78);
	OLED_GFX_SendByte(0x40);
	for (i = 0; i < 128; i ++)
	{
		OLED_GFX_SendByte(OLED_GFX_Buffer[Page][i]);
	}
	OLED_GFX_I2C_Stop();
}
