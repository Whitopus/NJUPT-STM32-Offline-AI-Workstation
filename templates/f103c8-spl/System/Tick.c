#include "stm32f10x.h"                  // Device header
#include "Tick.h"

static volatile uint32_t Tick_Ms;	//1ms节拍累计值，只有SysTick中断写入

/**
  * 函    数：初始化1ms系统节拍
  * 参    数：无
  * 返 回 值：无
  * 注意事项：只在启动时调用；先更新主频并设置NVIC分组
  */
void Tick_Init(void)
{
	uint32_t Cycles;
	uint32_t Priority;

	/*先关闭节拍，清除旧状态*/
	SysTick->CTRL = 0;
	Tick_Ms = 0;
	SCB->ICSR = SCB_ICSR_PENDSTCLR_Msk;
	Cycles = SystemCoreClock / 1000;

	/*分组由main设置，这里只设置SysTick优先级*/
	Priority = NVIC_EncodePriority(NVIC_GetPriorityGrouping(), 2, 0);	//SysTick抢占优先级为2
	NVIC_SetPriority(SysTick_IRQn, Priority);
	SysTick->LOAD = Cycles - 1;	//设置1ms重装值
	SysTick->VAL = 0;			//清空当前计数

	/*状态和优先级准备完成，最后开启计数与中断*/
	SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk |
		SysTick_CTRL_TICKINT_Msk | SysTick_CTRL_ENABLE_Msk;
}

/**
  * 函    数：读取当前毫秒计数
  * 参    数：无
  * 返 回 值：从Tick_Init开始的毫秒数
  * 注意事项：32位计数约49.7天回绕；单字读取不需要关中断
  */
uint32_t Tick_GetMs(void)
{
	return Tick_Ms;
}

/**
  * 函    数：判断指定时间间隔是否到达
  * 参    数：Start 起始毫秒计数
  * 参    数：Ms 等待间隔
  * 返 回 值：1为已到达，0为未到达
  * 注意事项：用无符号差处理回绕，两次检查间隔必须小于一圈
  */
uint8_t Tick_HasElapsed(uint32_t Start, uint32_t Ms)
{
	return Tick_GetMs() - Start >= Ms;
}

/**
  * 函    数：推进毫秒计数
  * 参    数：无
  * 返 回 值：无
  * 注意事项：仅由SysTick_Handler调用，显示和串口都不放在这里
  */
void Tick_OnSysTick(void)
{
	Tick_Ms ++;
}
