#include "stm32f10x.h"                  // Device header
#include "Serial.h"
#include "Config.h"

#define SERIAL_BUFFER_SIZE 256
#define SERIAL_BUFFER_MASK (SERIAL_BUFFER_SIZE - 1)
#define SERIAL_RX_SIZE 64
#define SERIAL_RX_MASK (SERIAL_RX_SIZE - 1)

static volatile uint8_t Serial_Buffer[SERIAL_BUFFER_SIZE];	//发送环形缓冲区，主循环写、中断读
static volatile uint8_t Serial_Head;						//发送缓冲的写位置
static volatile uint8_t Serial_Tail;						//发送缓冲的读位置
static uint32_t Serial_DropCount;							//整条发送请求被拒绝的次数

static volatile uint8_t Serial_RxBuffer[SERIAL_RX_SIZE];	//接收环形缓冲区，中断写、主循环读
static volatile uint8_t Serial_RxHead;						//接收缓冲的写位置
static volatile uint8_t Serial_RxTail;						//接收缓冲的读位置
static volatile uint32_t Serial_RxDropCount;				//接收错误或缓冲区满导致的丢弃次数

/*环形缓冲的分工参考libmaple的ring_buffer和usart_irq，原文件放在参考源码目录
  Head是下一次写的位置，Tail是下一次读的位置；空出一格，免得空和满都变成Head==Tail
  容量64和16都是2的幂，所以位置加1后用&掩码就能绕回数组开头*/

/**
  * 函    数：USART1收发初始化
  * 参    数：无
  * 返 回 值：无
  * 注意事项：启动时调用一次，先由main设置NVIC分组
  */
void Serial_Init(void)
{
	GPIO_InitTypeDef GPIO_InitStructure;
	USART_InitTypeDef USART_InitStructure;
	NVIC_InitTypeDef NVIC_InitStructure;

	/*开启时钟*/
	RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_USART1, ENABLE);

	/*先关闭收发中断，再建立缓冲区初值*/
	USART_ITConfig(USART1, USART_IT_TXE, DISABLE);
	USART_ITConfig(USART1, USART_IT_RXNE, DISABLE);
	Serial_Head = 0;
	Serial_Tail = 0;
	Serial_DropCount = 0;
	Serial_RxHead = 0;
	Serial_RxTail = 0;
	Serial_RxDropCount = 0;

	/*GPIO初始化*/
	GPIO_InitStructure.GPIO_Pin = GPIO_Pin_9;		//USART1_TX使用PA9
	GPIO_InitStructure.GPIO_Mode = GPIO_Mode_AF_PP;	//发送引脚由USART1驱动
	GPIO_InitStructure.GPIO_Speed = GPIO_Speed_50MHz;
	GPIO_Init(GPIOA, &GPIO_InitStructure);
	GPIO_InitStructure.GPIO_Pin = GPIO_Pin_10;				//USART1_RX使用PA10
	GPIO_InitStructure.GPIO_Mode = GPIO_Mode_IN_FLOATING;	//接收引脚使用浮空输入
	GPIO_Init(GPIOA, &GPIO_InitStructure);

	/*USART初始化*/
	USART_StructInit(&USART_InitStructure);							//默认8位数据、1位停止位、无校验、无流控
	USART_InitStructure.USART_BaudRate = SERIAL_BAUD_RATE;			//波特率由Config.h设置
	USART_InitStructure.USART_Mode = USART_Mode_Tx | USART_Mode_Rx;	//同时开启发送和接收
	USART_Init(USART1, &USART_InitStructure);
	USART_Cmd(USART1, ENABLE);

	/*NVIC初始化*/
	NVIC_InitStructure.NVIC_IRQChannel = USART1_IRQn;
	NVIC_InitStructure.NVIC_IRQChannelPreemptionPriority = 3;	//低于捕获和SysTick优先级
	NVIC_InitStructure.NVIC_IRQChannelSubPriority = 0;
	NVIC_InitStructure.NVIC_IRQChannelCmd = ENABLE;
	NVIC_Init(&NVIC_InitStructure);
	USART_ITConfig(USART1, USART_IT_RXNE, ENABLE);				//接收数据由中断放入缓冲区
}

/**
  * 函    数：计算发送缓冲的剩余空间
  * 参    数：无
  * 返 回 值：可继续写入的字节数，范围0~63
  * 注意事项：主循环计算期间，中断只会取走数据，剩余空间只会增加
  */
static uint8_t Serial_GetTxFreeBytes(void)
{
	uint8_t Head;

	Head = Serial_Head;
	/*从写位置数到读位置，减1留出空格；&掩码处理跨过数组末尾的情况*/
	return (Serial_Tail - Head - 1) & SERIAL_BUFFER_MASK;
}

/**
  * 函    数：将整条数据写入发送缓冲
  * 参    数：String 字符串
  * 参    数：Length 本次写入的字节数
  * 返 回 值：无
  * 注意事项：调用前已确认空间足够，复制完才发布Head
  */
static void Serial_TxPut(const char *String, uint8_t Length)
{
	uint8_t Head;
	uint8_t i;

	Head = Serial_Head;
	for (i = 0; i < Length; i ++)
	{
		Serial_Buffer[Head] = (uint8_t)String[i];
		Head = (Head + 1) & SERIAL_BUFFER_MASK;	//写到最后一格后，下一格回到0
	}
	/*先写好整条数据，再更新Head；发送中断看到新Head后才会取这些字节*/
	__DMB();
	Serial_Head = Head;
}

/**
  * 函    数：将完整字符串放入发送缓冲区
  * 参    数：String 以零结尾的字符串，最多255字节，换行由调用者提供
  * 返 回 值：1为整条入队，0为整条拒绝并累计一次丢弃
  * 注意事项：只允许主循环调用；成功不代表最后一位已经发完
  */
uint8_t Serial_SendString(const char *String)
{
	uint16_t Length;

	if (String == 0)
	{
		Serial_DropCount ++;
		return 0;
	}

	/*长度检查有上限，不在缓冲满时等待*/
	for (Length = 0; Length < SERIAL_BUFFER_SIZE; Length ++)
	{
		if (String[Length] == '\0')
		{
			break;
		}
	}
	if (Length > Serial_GetTxFreeBytes())
	{
		Serial_DropCount ++;
		return 0;
	}
	if (Length == 0)
	{
		return 1;
	}

	Serial_TxPut(String, (uint8_t)Length);
	USART_ITConfig(USART1, USART_IT_TXE, ENABLE);	//先发布Head，再启动发送中断
	return 1;
}

/**
  * 函    数：取出发送缓冲的一个字节并写入USART
  * 参    数：无
  * 返 回 值：1为发出一个字节，0为缓冲空
  * 注意事项：仅发送中断调用，先写DR再推进Tail，保持原来的收发顺序
  */
static uint8_t Serial_SendNextByte(void)
{
	uint8_t Tail;

	Tail = Serial_Tail;
	if (Tail == Serial_Head)
	{
		return 0;
	}
	USART_SendData(USART1, Serial_Buffer[Tail]);
	Serial_Tail = (Tail + 1) & SERIAL_BUFFER_MASK;
	return 1;
}

/**
  * 函    数：处理发送数据寄存器空中断
  * 参    数：无
  * 返 回 值：无
  * 注意事项：由USART1_IRQHandler转发，每次最多发送一个字节
  */
void Serial_TXHandler(void)
{
	if (USART_GetITStatus(USART1, USART_IT_TXE) != RESET)
	{
		if (Serial_SendNextByte() == 0)
		{
			USART_ITConfig(USART1, USART_IT_TXE, DISABLE);
		}
	}
}

/**
  * 函    数：将一个接收字节放入缓冲
  * 参    数：Byte 本次收到的字节
  * 返 回 值：无
  * 注意事项：仅接收中断调用，缓冲满时丢掉新字节并计数
  */
static void Serial_RxPut(uint8_t Byte)
{
	uint8_t Next;

	Next = (Serial_RxHead + 1) & SERIAL_RX_MASK;
	if (Next == Serial_RxTail)
	{
		Serial_RxDropCount ++;
		return;
	}
	Serial_RxBuffer[Serial_RxHead] = Byte;
	__DMB();	//先存好字节，再让主循环看到新的写位置
	Serial_RxHead = Next;
}

/**
  * 函    数：从接收缓冲取出一个字节
  * 参    数：Byte 返回字节的位置
  * 返 回 值：1为取到字节，0为缓冲空或指针无效
  * 注意事项：仅主循环调用，先取数据再推进Tail
  */
uint8_t Serial_GetRxByte(uint8_t *Byte)
{
	uint8_t Tail;

	if (Byte == 0 || Serial_RxTail == Serial_RxHead)
	{
		return 0;
	}
	Tail = Serial_RxTail;
	*Byte = Serial_RxBuffer[Tail];
	__DMB();	//先取走这一格，再挪Tail；挪完后接收中断就能覆盖这一格
	Serial_RxTail = (Tail + 1) & SERIAL_RX_MASK;
	return 1;
}

/**
  * 函    数：处理USART1收发中断
  * 参    数：无
  * 返 回 值：无
  * 注意事项：先读SR再读DR清除接收错误，每次最多接收一个字节
  */
void Serial_IRQHandler(void)
{
	uint32_t Status;
	uint8_t Byte;

	Status = USART1->SR;
	if (Status & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE | USART_SR_NE))
	{
		Byte = (uint8_t)USART_ReceiveData(USART1);
		if (Status & (USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE))
		{
			Serial_RxDropCount ++;
		}
		else
		{
			Serial_RxPut(Byte);
		}
	}
	Serial_TXHandler();
}

/**
  * 函    数：读取被拒绝的字符串数量
  * 参    数：无
  * 返 回 值：累计拒绝次数
  * 注意事项：在主循环读取；包括过长、空指针和空间不足
  */
uint32_t Serial_GetDropCount(void)
{
	return Serial_DropCount;
}

/**
  * 函    数：读取接收丢弃计数
  * 参    数：无
  * 返 回 值：缓冲满或UART接收错误导致的累计丢弃次数
  * 注意事项：校验/噪声/帧/过载错误的字节不交给应用
  */
uint32_t Serial_GetRxDropCount(void)
{
	return Serial_RxDropCount;
}
