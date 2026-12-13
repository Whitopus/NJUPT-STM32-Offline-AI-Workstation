# NJUPT-STM32-Offline-AI-Workstation

**南京邮电大学（NJUPT）电赛校初选 · 单片机方向 · `STM32F103C8T6` 同款主板特化离线 AI 工作站**

[![CI](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/actions/workflows/ci.yml/badge.svg)](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/actions/workflows/ci.yml)
[![MCU](https://img.shields.io/badge/MCU-STM32F103C8T6%20(72MHz)-blue.svg)](knowledge/f103c8.json)
[![Toolchain](https://img.shields.io/badge/Toolchain-Keil%20ARMCC%205.06u7%20%2F%20SPL-orange.svg)](tools/keil_build.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

一套专为 **90 分钟断网考场** 打造的本地 AI 嵌入式工程脚手架：内置 **25 个防坑 SPL C 积木**、**OLED 像素级碰撞预审**、**硬件引脚与缺失外设硬门禁**、**南邮同款主板与实验室仪器防烧档案**，让普通本地 35B 量化模型也能稳定一次编译 `0 Error / 0 Warning`。

> **2027 届南邮校初选实考战绩**：任务 1～3 一次通过 **全部满分**；针对任务 4 暴露的“F103C8 无片内 DAC”缺口，考后已补齐 `WaveGen`（PWM+RC / SPI DAC）与 `HW_MCU_MISSING_PERIPH` 硬门禁，详见 [2027 校初选实战复盘](docs/2027-NJUPT-Retrospective.md)。

---

## 一、30 秒核对：你是不是同款主板？

本仓库的默认引脚顺位与审计红线，完全针对南邮校初选常见的 **STM32F103C8T6 最小系统板 + 直插 OLED + MK024743 散件** 物理结构定制：

| 器件 | 同款硬件特征 | 本仓默认映射与物理约束 |
|---|---|---|
| **主控板** | `STM32F103C8T6` 蓝板 + `ST-Link V2` + `CH340` | 禁用 `PA13/14` (SWD)、`PA15/PB3/4` (JTAG)、`PB2` (BOOT1)、`PC13/14/15` |
| **0.96" OLED** | 4 针 SSD1306 白色屏，**直插 `PB8/PB9`** | `SCL=PB8, SDA=PB9`；**模块物理遮挡 `PB3~PB7`，严禁使用 `PB5/6/7` 与 `TIM4`** |
| **RGB 灯珠** | 4 脚直插 5mm **共阳裸灯珠**（`COM` 最长脚接 `3.3V`） | `R=PB0, G=PB1, B=PB10`，`active_low=1U`，三色必须各自独立串限流电阻 |
| **HC-SR04** | 超声波测距（`Echo` 为 5V 电平） | 单路 `PB13/PB14`（遇 4×4 键盘让位 `PA5/PB11`），`Echo` 必接 5V 容忍（FT）脚 |
| **蜂鸣器** | 有源低电平触发 / 无源模块 | 有源 `PB12`；无源默认 `PA6 (TIM3_CH1)`，示波器/电机题自动让位 `PA1 (TIM2_CH2)` |
| **4×4 矩阵键盘** | 蓝色 `MH` 8 针直排（正放 `R1..R4 C1..C4`） | 4+4 整排直插 `PB12..15` + `PA0..3` |
| **DHT11** | 黑色 `V225` 3 脚板（背面 `G N D V` 丝印） | 默认 `PB15`，遇 4×4 键盘让位 `PB11` |

```text
  STM32F103C8T6 物理遮挡示意图（OLED 直插 PB8/PB9）
  ┌──────────────────────────────────────────┐
  │  PB9 (SDA)  PB8 (SCL)  [OLED 4针直插区]   │
  │  PB7  PB6  PB5  PB4  PB3  ← 被 OLED 遮挡 │  ❌ 严禁分配 PB3~PB7 与 TIM4
  └──────────────────────────────────────────┘
```

<!-- 如果你拍摄了主板俯拍图 docs/assets/board_topview.jpg，取消下面这行注释即可展示：
![同款主板与面包板俯拍图](docs/assets/board_topview.jpg)
-->

**不是完全同款也能用（3 行快速适配）**：
- 若你的 OLED 飞线连接、未遮挡 `PB3~PB7`：可在 `tools/stm32_hw_audit.py` 放开对应脚位；
- 若你的 RGB 是**共阴**（公共脚接 `GND`）：初始化时把 `active_low` 改为 `0U`；
- 若你的 Keil 不在 `D:\Keil_v5`：`tools/keil_build.py` 会自动扫描常见盘符，也支持设置环境变量 `KEIL_UV4`。

---

## 二、核心工作流与效果展示

把“让 AI 自由发挥”变成 **5 步受控流水线**，每一步都有机器工具兜底：

```text
1. start_exam.py    ──▶ 一键生成考场工程 + 按需拷贝积木 + 注入阶段卡
2. PLAN (AI)        ──▶ 输出四表 + oled_preview.py --strict 零碰撞绿图 + 自动字模
3. ARCH.md          ──▶ 用户确认后落盘硬表（资源/引脚/列宽）
4. DO (AI, 逐题)    ──▶ 只写指定任务，禁止混用底层 OLED/串口 API
5. verify_step.py   ──▶ ARMCC 5.06u7 编译 + stm32_hw_audit.py + 自动生成 WIRING.md
```

![OLED 排版蓝图预览](examples/oled_blueprints_sheet.png)

### 25 个防坑 C 积木（`modules/contest-kit/`）

| 类别 | 模块名 | 核心防坑设计 |
|---|---|---|
| **显示与交互** | `OledUi` / `Key` / `RgbLed` / `Buzzer` / `KeyMatrix` | 整帧双缓冲防闪、20ms 消抖+单击/双击/长按、共阳 RGB 软 PWM、4×4 矩阵 |
| **串口与命令** | `CmdParser` / `SerialFmt` / `Uart2` | 支持 CR/LF 与 20ms 空闲断帧、内置 `HexFrame` 二进制帧、定点格式化 |
| **调度与存储** | `TaskFrame` / `SoftTimer` / `FlashStore` / `MathKit` | 非阻塞轮询框架、回绕安全软定时、末页掉电保存、定点 PID/卡尔曼/RMS |
| **采集与传感** | `AdcSimple` / `Capture` / `FreqCap` / `DualCap` / `Ultrasonic` / `Dht11` / `Encoder` | 5 点中值+跳变门控抗飞点、搜锁/稳态双超时、ADC1+TIM3+DMA 示波采集 |
| **输出与波形** | `PwmOut` / `Breath` / `PulseGen` / `Servo` / `Motor` / `PhaseSync` / `WaveGen` | 定数脉冲串、同频移相跟随、**64 点 DDS 任意波（PWM+RC / SPI DAC）** |

---

## 三、南邮同款主板 & 实验室仪器血泪防坑卡

完整档案见 [knowledge/my-hardware.md](knowledge/my-hardware.md) 与 [knowledge/lab-instruments.md](knowledge/lab-instruments.md)，考前必背 8 条：

1. **共阳 RGB 禁止只在 `COM` 串 1 颗电阻**：红灯压降 ~1.9V 会钳死公共点，导致绿/蓝灯被抢灭、白灯变红；`R/G/B` 必须各串独立限流电阻。
2. **信号发生器 `DG1032Z` 必切 `High Z`**：`Utility → ChannelSet → OutputSet → Imped → High Z`，否则 `50Ω` 默认负载直连高阻 `PA4` 会导致电压翻倍，直接烧引脚！
3. **信号发生器防负压设法**：用 `HiLevel = 3.0V`、`LoLev = 0.0V` 直推 STM32 单极性 ADC，入口串 `1kΩ` 保护电阻。
4. **示波器 `MSO5104` 必开 `DC` 耦合**：测 0~3.3V 单极性波形选 `AC` 耦合会滤掉直流偏置，产生负压假象；核对 `1X / 10X` 探头衰减比。
5. **直流电源 `SPD3303X-E` 严禁误开 `Series` 串联模式**：必须确认 `Independent` 独立输出，空载调准电压限流再接板。
6. **黑色 `V225` DHT11 丝印陷阱**：背面 `G N D V` 不是 `GND+V`，而是 `G=GND, N=NC, D=DATA, V=VCC`。
7. **4×4 矩阵键盘倒拿反序**：黄色排针朝上为 `R1..R4 C1..C4`，朝下倒拿顺序完全相反，插线前务必认丝印。
8. **`CH340` USB-TTL 悬空 `VCC`**：由 ST-Link 统一供 `3.3V` 时，`CH340` 只接 `TX/RX/GND`，`VCC` 悬空防倒灌。

---

## 四、5 分钟本地离线部署

### 1. 环境准备
- **系统**：Windows 10 / 11
- **Python**：3.10+，安装依赖：
  ```bash
  pip install -r requirements.txt
  ```
- **Keil MDK 5**：安装 ARMCC 5.06u7（默认自动探测 `C:/D:/E:\Keil_v5`，或设置环境变量 `KEIL_UV4`）。
- **本地 AI 客户端（推荐 Bionic / LM Studio）**：
  - 实测主力模型：`Qwen4-35B-A3B-UD-Q4_K_M`（推荐 `contextLength = 65536`，`reasoning.budgetTokens = 4096`），详细配置见 [bionic/SETUP.md](bionic/SETUP.md)。
- **（可选）离线串口助手推荐**：推荐使用开源的 `Conductance-lab/SerialWeb`（AGPL-3.0，单文件 HTML 免安装）、`SSCOM` 或 `VOFA+`（本仓库未内置其源码）。

### 2. 验证本地回归测试（无需 Keil 也可跑）
```bash
py -X utf8 scripts/run_tests.py
```

### 3. 考场三步开题
```bash
# 1. 创建新题工程并按需勾选积木
py -X utf8 tools/start_exam.py --name 2027_exam

# 2. 在 Bionic 中打开 work/2027_exam，按 CONTEST_PLAYBOOK.md 依次执行 PLAN -> 确认 -> DO

# 3. 每次改完代码运行一键验收（ARMCC 编译 + 硬件审计 + 自动更新 WIRING.md）
cd work/2027_exam
py -X utf8 verify_step.py
```

> **可选增强**：如需离线检索 ST 官方手册（`DS5319`/`RM0008` 等）或使用南邮校徽图标 `--icon njupt`，请分别按 [knowledge/official/README.md](knowledge/official/README.md) 与 [knowledge/assets/README.md](knowledge/assets/README.md) 指引自行补齐版权文件。

---

## 五、许可与合规声明

- **开源协议**：本项目自研代码与文档采用 [MIT License](LICENSE)；第三方库（ST SPL / ARM CMSIS 等）归属详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **合规声明**：本项目仅用于**校内电赛合规离线备赛与嵌入式工程学习**，请严格遵守当届竞赛组委会关于自带模板与离线工具的参赛规定。
