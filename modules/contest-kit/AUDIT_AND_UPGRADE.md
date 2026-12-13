# 考场 12 大即插即用积木库 (`modules/contest-kit`) 深度优化与审计报告

## 1. 本轮解决的真机硬件硬伤与重构清单

1. **`Ultrasonic`**：由 `Delay_us(10)` 粗步进改为 **`DWT_CYCCNT` 纳秒级精确测宽**（消除 10%~20% 累积误差），Echo 改为 `IN_FLOATING` 保护 5V FT 引脚，新增 `Ultrasonic_Median3` 三点中值滤波与 `Ultrasonic_PollMm`（60ms 最小触发间隔节流）。
2. **`Dht11`**：读取 40 位数据窗口加入 `__get_PRIMASK` / `__disable_irq` 关中断临界区保护（防 `SysTick`/`USART1` 打断 `40us` 采样），新增 `Dht11_Poll`（`>=1000ms` 节流+缓存）。
3. **`Encoder`**：替换为 **16 态格雷码状态转移查表**，彻底免疫 EC11 触点弹跳毛刺，新增 `Encoder_ApplyDelta` 带钳位步进器。
4. **`Key`**：扩展至 6 路，新增上电按住防误触保护（必须先松手才允许触发）、`Key_PollEvent`（短按 vs 1500ms 长按，长按松手不误发短按）、`Key_PollRepeat`（按住连发）。
5. **`Servo` / `Breath` / `Motor`**：全部补齐 `TIM_DeInit(TIM2)`、推挽低电平安全上电、`TIM_OC1PreloadConfig` + `TIM_ARRPreloadConfig` 预装载（杜绝上电猛打与调占空比毛刺）；`Motor` 换向前先清 `CCR1` 并新增 `Motor_Brake` / `Motor_Coast`。
6. **`Buzzer`**：无源模式补齐 `TIM4` 预装载；新增 `Buzzer_ServicePulse`（非阻塞周期脉冲报警，有源 `PB12` / 无源 `PB6` 通用）与 `Buzzer_NoteToHz(1..7)`。
7. **`AdcSimple`**：新增多通道注册 `AdcSimple_AddChannel` 与 `AdcSimple_ReadAvgRaw`（`samples>=4` 自动剔除最大最小值求均值）。

## 2. 新增 3 大通用积木模块

- **`RgbLed.h/.c`**：一键支持共阴(`0`)/共阳(`1`)极性切换，内置变化门控与独立通道置位/复位（零全灭毛刺）及非阻塞闪烁报警。
- **`SoftTimer.h/.c`**：多实例正计时/单次倒计时/循环倒计时闪烁（`uint32_t` 回绕安全 + 暂停续接）。
- **`CmdParser.h/.c`**：串口拆包/错帧自动恢复 + 严格无符号整数与键值对（`SET=`/`DIST=`）解析。

## 3. 真实编译与回归验证证据

- **全量 12 模块真实 Keil 编译**（`work/contest-kit-verify`，构建 ID `runs/20261205T135906Z-e3e19963`）：ARMCC 5.06u7 **`0 errors, 0 warnings`**，`HW_AUDIT: exit=0`。
- **全量 12 模块独立宿主 C 回归**（`tests/test_contest_kit_host.py`）：**`exit=0, SUMMARY fails=0`**。
- **`--with-kit` 端到端开题烟雾测试**：`new_delivery.py kit-smoke-tmp --with-kit` 生成后直接 Keil 编译 **`0 errors, 0 warnings`**。

## 4. 仍需实板验证的边界

- 上述为 ARMCC 5 编译与宿主 C 桩验证，**不替代实板验收**。DHT11 实际时序、EC11 实际每格脉冲数（2 或 4）、HC-SR04 5V/3.3V 电平兼容与 SG90 电源去耦仍需上板实测确认。
