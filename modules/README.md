# 模块导航

本目录包含面向 `STM32F103C8T6`（72 MHz / SPL / Keil ARMCC 5.06u7）的竞赛工程积木与时序模块：

- **`modules/contest-kit/`**：25 个防坑 C 积木（按需由 `tools/start_exam.py` 自动拷贝到 `work/<题名>/System/`）：
  - **基础底座**：`OledUi`、`Key`、`RgbLed`、`Buzzer`、`SysDiag`
  - **串口与命令**：`CmdParser`、`SerialFmt`、`Uart2`
  - **调度与存储**：`TaskFrame`、`SoftTimer`、`FlashStore`、`MathKit`
  - **采集与传感**：`AdcSimple`、`Capture`、`FreqCap`、`DualCap`、`Ultrasonic`、`Dht11`、`Encoder`、`KeyMatrix`
  - **输出与执行**：`PwmOut`、`Breath`、`PulseGen`、`Servo`、`Motor`、`PhaseSync`、`WaveGen`
- **`modules/timing/`**：`Periodic.c` / `Periodic.h`，回绕安全的单上下文周期调度模块。
