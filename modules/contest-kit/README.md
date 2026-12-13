# 考场即插即用硬件驱动积木库 (`modules/contest-kit`)

24 个可选模块和母版随附的 `Capture`、`PhaseSync` 面向 ARMCC 5.06u7。用 `start_exam.py` 或 `new_delivery.py` 安装，自动加入 Keil 工程并合并所需中断向量。

| 模块 | 默认硬件资源 | 核心防呆特性 |
| :--- | :--- | :--- |
| `Key.h/.c` | 任意 6 路 GPIO (`IPU`) | 20ms 非阻塞消抖、短按/长按/连发、上电按住防误触、`uint32_t` 回绕安全 |
| `Buzzer.h/.c` | `PB12` (有源低电平) 或 `PA6 / TIM3_CH1` (无源，示波器题改 `PA1`) | `Buzzer_InitActiveLow` 适配有源模块；无源支持 `Buzzer_InitPin` 避开 `PB6` 遮挡、同频只改 CCR 无复位更新、高低音阶表与 `IsToneCapable` |
| `Breath.h/.c` | `TIM2_CH1 (PA0)` | 固定 1kHz 时基，仅写 `TIM_SetCompare1` 更新占空比，72MHz 不饱和 |
| `Ultrasonic.h/.c` | `Trig=PB13` (1kΩ 下拉) + `Echo=PB14` (5V 容忍) | 支持 `EnableExti` + `PollAsyncMm` 主循环 0 等待测距（60ms 节流 + 30ms 超时），兼容阻塞版 |
| `AdcSimple.h/.c` | `ADC1` (`PA0..7, PB0..1`) | 切通道自动哑采样消串扰、239.5 周期高阻兼容、自动补配 `AIN`、内部 `VDDA`/芯片温度、分压/线性映射/EMA 滤波/滞回（与 `Capture` 互斥） |
| `Dht11.h/.c` | 任意 GPIO 单总线 | 关中断临界区 + 1s 缓存节流（注意单次读会阻塞 20ms + 关中断 4ms） |
| `Encoder.h/.c` | 任意 2 路 `IPU` 引脚 | 16 态格雷码抗弹跳；支持 `EnableExti` + `TakeIrqDelta` 中断防漏步，兼容轮询 |
| `Servo.h/.c` | `TIM2_CH1 (PA0)` | SG90 180° 舵机（50Hz，500~2500µs），仅写 CCR 不复位 TIM2 |
| `Motor.h/.c` | 2 路方向脚 + `TIM3_CH1 (PA6)` | TB6612 直流电机（-100~+100），换向先清 CCR + 刹车/滑行（与 `Capture` 互斥） |
| `RgbLed.h/.c` | 任意 3 路 GPIO | 共阴/共阳极性一键切换，零全灭毛刺 + 非阻塞闪烁报警 |
| `SoftTimer.h/.c` | 纯软件（无硬件占用） | 正计时/单次倒计时/循环倒计时闪烁，`uint32_t` 回绕安全 + 暂停续接 |
| `CmdParser.h/.c` | 纯软件（无硬件占用） | 串口拆包/20ms 空闲断帧/全能文本解析（有符号/定点小数/CSV/忽略大小写）+ 内置 `HexFrame` 二进制拆包器 |
| `PwmOut.h/.c` | `TIM2/3`（正赛禁用 `TIM1` 与 `TIM4` 作通用 PWM） | 1Hz~20kHz 可变频 PWM + 0.1% 占空比分辨率，无毛刺更新 |
| `TaskFrame.h/.c` | 纯软件（无硬件占用） | 双层非阻塞状态机（任务生命周期 + 全局兜底清理 + 任务内子步骤 + `PeriodGate` 周期节拍） |
| `FlashStore.h/.c` | 内部 Flash 末页 (`0x0800FC00`) | 掉电保存结构体 + 校验和（擦写暂停 CPU 20~40ms，仅限空闲/按键确认瞬间写） |
| `SysDiag.h/.c` | `PC13` + `USART1` + `DBGMCU` | `PC13` 非阻塞心跳、`ReportBoot`（HSE/DWT/IDCODE 启动自检）、HardFault 现场打印 |
| `SerialFmt.h/.c` | `USART1` (`Serial.h`) | `SerialFmt_Printf` / `PrintfBlocking` / `SendCsvInt` 与排空防竞态二进制发送（替代不存在的 `Serial_Printf`） |
| `OledUi.h/.c` | `OLED_GFX.h` 显存 | 6×8/8×16/16×32 三级字号、分栏 `SplitRow` 防截断、反白不透明汉字 `Ex`、圆角矩形/竖向柱条 `VBar`/网格/带阈值虚线波形、SSD1306 硬件显控及脏页加速 |
| `MathKit.h/.c` | 纯软件 | 定点换算、滤波和 PID |
| `DualCap.h/.c` | `TIM2 PA0/PA1` | 1 MHz 上升沿时间戳、双路频率、同频鉴相和 A 沿中断钩子 |
| `PulseGen.h/.c` | `TIM3_CH1 PA6 DMA1_CH3` | DMA 预装定数脉冲串，硬件单脉冲及立即停输出 |
| `FreqCap.h/.c` | `TIM1_CH1 (PA8)` | 硬件 PWM 输入捕获测方波频率(0.1Hz)与占空比(0.1%)，支持低频时基与拔线归零（与 `PhaseSync` 互斥） |
| `KeyMatrix.h/.c` | 任意 8 路 GPIO（按需注入） | 适配 `QYF-JP02` 4×4 矩阵键盘，行开漏扫描防短路 + 20ms 消抖 + 字符映射 |
| `Uart2.h/.c` | `USART2 (PA2/PA3)`（按需注入） | 第二串口 256B 中断环形缓冲收发、动态改波特率、`FlushTx`（与 `PA2/PA3` 其他外设互斥） |

## 资源互斥提示
- 双路先 `Tick_Init()` 再 `DualCap_Init(72000000U,300U)`，超时长于最长周期。每路至少两沿才有效。只在同频且两路有效时使用相位，B 滞后为正，校零用 `DualCap_WrapPhase(r.P_x10-zero)`。A 沿钩子只做短操作，避免同时擦写 Flash 或读 DHT11。
- `PulseGen_Init(72000000U,1000000U)` 后 `PulseGen_Burst(200U,400U,15U)` 输出 200 Hz、40%、15 个脉冲。周期须为 2..65536 ticks，高低各至少 1 tick。忙时请求返回 0，结束后重新传参。同步模式用 `PulseGen_OneShot(width_ticks)`，零宽或 `PulseGen_Stop()` 立即关断。相位死区或丢信号须在主循环关断并禁止钩子重触发。
- 两模块可同时使用，分别独占 TIM2、TIM3。不要叠加对应定时器的 PWM、舵机、电机、蜂鸣或 Capture。开题自动转发 TIM2 和 DMA1_Channel3 中断。
- `OledUi_DrawSymbol6x8` 用 `OLED_SYM_*`。持续越限用零初始化的 `HoldGate`。单字节帧头、定长且校验含头时用零初始化的 `HexWindow`，返回 1 当次读取 data；变长或双帧头用原 HexFrame。
- `Breath`、`Servo` 与 `PwmOut` 共用 `TIM2` 时基；同一定时器只启用一个频率。
- `Motor` 与 `Capture` 共用 `TIM3`（`Motor_Init` 会执行 `TIM_DeInit(TIM3)`），示波器类题禁止使用 `Motor`。
- `AdcSimple` 与 `Capture` 共用 `ADC1`，示波器类题禁止调用 `AdcSimple_Init`。
- `Buzzer` 默认占用 `PA6 (TIM3_CH1)`（与 `Capture`/`Motor` 互斥，示波器/电机题改用 `Buzzer_InitPin(GPIOA, GPIO_Pin_1, 72000000U)`）；`Capture` 占用 `TIM3` + `ADC1` + `DMA1_CH1`；`PhaseSync` 占用 `TIM1_CH1 (PA8)` + `TIM1_CH4 (PA11)`；`Ultrasonic` Echo 固定在 `PB14`；`PB3~PB7` 被 OLED 物理遮挡禁止使用。
