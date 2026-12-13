#include "stm32f10x.h"                  // Device header
#include "Delay.h"

/*参考网上的DWT延时写法，寄存器地址对照ARM的core_cm3.h核过
  这里的旧CMSIS没有DWT结构体，所以直接写地址，不能照新例程用DWT->CYCCNT*/
#define DWT_CTRL (*(volatile uint32_t *)0xE0001000)
#define DWT_CYCCNT (*(volatile uint32_t *)0xE0001004)
#define DWT_CYCCNTENA 1

static uint32_t Delay_CyclesPerUs;	//1us对应的内核周期数

/**
  * 函    数：开启DWT内核周期计数器
  * 参    数：无
  * 返 回 值：无
  * 注意事项：先调用SystemCoreClockUpdate；不占用SysTick
  */
void Delay_Init(void)
{
	Delay_CyclesPerUs = SystemCoreClock / 1000000;
	CoreDebug->DEMCR &= ~CoreDebug_DEMCR_TRCENA_Msk;	//先清再开跟踪功能
	CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
	DWT_CTRL &= ~DWT_CYCCNTENA;	//停计数，清零后重新开始
	DWT_CYCCNT = 0;
	DWT_CTRL |= DWT_CYCCNTENA;
	__nop();
	__nop();
	__nop();
}

/**
  * 函    数：微秒忙等待
  * 参    数：Us 延时时间，单位us，本工程单次最多传1000
  * 返 回 值：无
  * 注意事项：先初始化；中断会使实际耗时变长，真实延时精度尚未测量
  */
void Delay_us(uint32_t Us)
{
	uint32_t Start;

	if (Us == 0)
	{
		return;
	}
	Start = DWT_CYCCNT;
	while ((uint32_t)(DWT_CYCCNT - Start) < Us * Delay_CyclesPerUs)
	{
	}
}

/**
  * 函    数：毫秒忙等待
  * 参    数：Ms 延时时间
  * 返 回 值：无
  * 注意事项：仅用于OLED上电准备，不用于后续周期任务
  */
void Delay_ms(uint32_t Ms)
{
	while (Ms != 0)
	{
		Delay_us(1000);
		Ms --;
	}
}
