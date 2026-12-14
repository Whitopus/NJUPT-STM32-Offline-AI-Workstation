<div align="center">

# NJUPT-STM32-Offline-AI-Workstation

**面向端侧离线本地部署小模型的南京邮电大学（NJUPT）电赛校初选 · 单片机方向 · 全标准库（SPL，非 HAL）工程工作站**

[![CI](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/actions/workflows/ci.yml/badge.svg)](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/Release-v1.2.0-blue.svg)](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/releases)
[![MCU](https://img.shields.io/badge/MCU-STM32F103C8T6%20(72MHz)-007EC6.svg)](knowledge/f103c8.json)
[![Toolchain](https://img.shields.io/badge/Toolchain-Keil%20ARMCC%205.06u7%20%2F%20%E6%A0%87%E5%87%86%E5%BA%93SPL%20(%E9%9D%9EHAL)-orange.svg)](tools/keil_build.py)
[![Tests](https://img.shields.io/badge/Host%20Tests-7%20Suites%20Passed-brightgreen.svg)](scripts/run_tests.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[核心功能与痛点](#-一核心功能性专为端侧离线本地部署小模型打造) · [本机与三模型实测](#-二作者本机实测环境与三模型真实对比) · [OLED 与多板型适配](#-三硬件形态适配与-096-白色-oled-硬性参数) · [闭环架构](#-四系统架构与-90-分钟考场闭环) · [快速上手](#-五5-分钟快速上手) · [二次改造专栏](docs/CUSTOMIZE_WITH_YOUR_AI.md) · [真题汇编与防烧铁律](#-六核心积木库真题汇编与防烧铁律)

</div>

---

## 🎯 一、核心功能性：专为「端侧离线本地部署小模型」打造

本仓库是一套专为 **消费级笔记本端侧离线小模型**（如 8B～35B MoE 量化模型）设计的 `STM32F103` 标准库（SPL）受控工程脚手架。它通过外部确定性工具链与分阶段上下文隔离，弥补端侧小模型在 **90 分钟全断网考场** 中容易出现的幻觉、长程遗忘与引脚撞车问题，让端侧小模型也能稳定交付 `0 Error / 0 Warning` 的可烧录综合程序。

<div align="center">

<table>
  <tr>
    <td align="center" valign="middle" width="260">
      <h3>🧠 端侧小模型友好</h3>
      阶段卡分治 · 逐题隔离<br/>
      显著降低 8B～35B 幻觉
    </td>
    <td align="center" valign="middle" width="260">
      <h3>🛡️ 25 积木 · 7 门禁</h3>
      纯标准库 SPL（非 HAL）<br/>
      Keil 0E0W 率 <b>81.9%</b>
    </td>
    <td align="center" valign="middle" width="260">
      <h3>🏆 2027 实考验证</h3>
      90 分钟断网前三题满分<br/>
      考后补齐 <code>WaveGen</code>
    </td>
  </tr>
</table>

</div>

### ❌ 端侧小模型 / 考场痛点 vs ✅ 本仓库如何根治

| ❌ 痛点 | ✅ 核心功能 | 🔧 解决机制 |
|---|---|---|
| **API 瞎编混用** | 25 个防坑 SPL 积木 | 统一 `OledUi` / `SerialFmt` / `CmdParser`，禁混用 `OLED_ShowString` 与 `Serial_Printf` |
| **OLED 越界乱码** | `oled_preview --strict` | 编码前 1:1 像素碰撞预审 + `gen_oled_font/icon.py` 自动导字模 |
| **引脚与外设幻觉** | `stm32_hw_audit.py` 硬门禁 | 拦截 `SWD/JTAG/PB2/PC14`、OLED 遮挡脚、漏 Init 及 `C8` 无片内 `DAC/TIM6` |
| **编译缓存失控** | `verify_step.py` 隔离联编 | 隔离快照调 ARMCC 5.06u7，强制 `0错0警 + 硬件审计 + 接线单` 三位一体 |
| **考场接线烧板** | `wiring_guide.py` + 防烧档案 | 全绿自动出实物 `WIRING.md`，附 `DG1032Z` 切 `High-Z`、共阳 RGB 分阻红线 |
| **模型卡顿超时** | 3,100+ 轮基准与调参指南 | 实测对比 `Qwen4` / `3.6` / `3.8`，给出 `budgetTokens` 封顶与 6GB～24GB+ 分档配置 |

> [!IMPORTANT]
> **2027 届南邮校初选实考战绩**：
> 在 90 分钟全断网考场中，本工作站配合端侧 `Qwen4-35B-A3B` 完成 **任务 1～3 一次编译通过且全部满分**；针对任务 4 暴露的“F103C8 无片内 DAC”缺口，考后已补齐 **`WaveGen` 任意波形发生器**（`TIM3 PA6` PWM+RC / 外置 SPI DAC）与 **`HW_MCU_MISSING_PERIPH` 静态硬门禁**。详见 [2027 校初选实战复盘](docs/2027-NJUPT-Retrospective.md)。

---

## 💻 二、作者本机实测环境与三模型真实对比

> [!NOTE]
> **软件库前提说明**：本仓库全部 Keil 工程模板与 25 个 C 积木均基于 **STM32F10x 标准外设库（SPL，Standard Peripheral Library）** 编写，**不是 HAL 库**，也不依赖 STM32CubeMX（非常适合按江协科技 / 标准库路线备赛的同学；使用 HAL 库的同学可参考本仓的阶段卡流程、`oled_preview.py` 与硬件/仪器防坑文档）。

| 维度 | 作者实考配置 | 说明 |
|---|---|---|
| **硬件实物** | **`STM32F103C8T6` 蓝板 + 830 孔面包板 + 散件手动拼装** | **非固定成品学习板**；0.96" 4 针白色 OLED 直插 `PB8/PB9`（物理遮挡 `PB3～PB7`）；配 `ST-Link V2`、`CH340`、4 脚直插共阳 RGB、`HC-SR04`、`V225` DHT11、有源/无源蜂鸣器、`MH` 4×4 矩阵键盘等 |
| **PC 算力平台** | `Intel Core Ultra 9 275HX` (24C24T) + **`32 GB DDR5-6400`** + **`RTX 5070 Ti Laptop (12 GB VRAM)`** + 1 TB NVMe SSD | Windows 11 + Keil MDK 5 (`ARMCC 5.06u7`) + Python 3.12 |
| **端侧离线 AI** | **[LM Studio Bionic](https://lmstudio.ai/docs/bionic)** + **[Qwen4-35B-A3B-UD-Q4_K_M](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF)** | **上下文 / 思考**：`ctx ≥64k`（能高则高防 `compact`，128k 几乎零压缩）· `budget 4096`<br/>**卸载 / 加速**：`cpuExpert 0.82` · `KV q8_0` · `MTP 3`<br/>**通用性**：兼容任意支持终端调用的 Coding Agent |

### 本机 Bionic 三模型真实日志对比（3,100+ 轮实测，仅作参考）

| 模型 | 架构 | 加载 | Prefill | Decode | 实测结论 |
|---|---|---:|---:|---:|---|
| **`Qwen4-35B-A3B`**<br/><sub>`UD-Q4_K_M`</sub> | MoE<br/><sub>35B / 3B激活</sub> | **10.0 s** | **199.9** tok/s | **49.3** tok/s<br/><sub>峰值 67.3</sub> | **考场主力**：MTP 接受率 **48.6%**，VRAM `~11.2/12 GB`、RAM `~80%`；Keil 单次 0E0W 率 **81.9%** |
| **`Qwen3.6-35B-A3B`**<br/><sub>`UD-Q4_K_M`</sub> | MoE<br/><sub>35B / 3B激活</sub> | 17.0 s | 187.3 tok/s | 49.1 tok/s | 速度接近 Qwen4，但加载慢约 70%，复杂排版遵循度略弱 |
| **`Qwen3.8-27B`**<br/><sub>`Q4_K_M`</sub> | Dense<br/><sub>27B 密集</sub> | 11.0 s | 51.0 tok/s | **9.3** tok/s | 超 12 GB 显存拆半落内存后受限于 DDR5 带宽，速度仅 MoE 的 **1/5** |

> 🔗 **快捷跳转与调参指南**：
> - **[📊 完整本机实测报告与不同电脑配置选型指南](docs/MODEL_BENCHMARK_AND_PC_GUIDE.md)**（含 6GB/8GB/12GB/16GB+ 显存分档推荐参数）
> - **进阶提速可选**：8GB～16GB 显存且内存 ≥32GB 的进阶玩家，可评估使用 [Strata](https://github.com/Niko1221/Strata)（MoE 三级专家缓存引擎）进一步加速 `Qwen4-35B-A3B`，适用条件见 [基准指南第七节](docs/MODEL_BENCHMARK_AND_PC_GUIDE.md#七进阶加速可选方案使用-strata-加速-qwen4-35b-a3b)。
> - [Qwen4 GitHub](https://github.com/QwenLM/Qwen4) · [Unsloth Qwen4-35B-A3B GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) · [Unsloth 本地部署指南](https://unsloth.ai/docs/models/qwen4) · [LM Studio](https://lmstudio.ai) · [Bionic 文档](https://lmstudio.ai/docs/bionic)

---

## 🧩 三、硬件形态适配与 0.96" 白色 OLED 硬性参数

> [!WARNING]
> **默认屏幕参数约定（换屏必看）**：本仓库所有显示驱动与排版预审工具**默认针对 0.96" 4 针白色 OLED** 设计。**使用者若有意更换其他屏幕**（如 1.3" `SH1106`、7 针 SPI OLED、黄蓝双色屏、TFT/LCD 彩屏或更改 I²C 引脚），**请自行调整** `templates/f103c8-spl/Hardware/OLED.c/.h`、`modules/contest-kit/OledUi.c/.h`、`tools/oled_preview.py` 与 `knowledge/my-hardware.md` 中的对应参数！

| 默认屏幕参数项 | 本仓库固定约定 | 备注 |
|---|---|---|
| **驱动芯片** | `SSD1306` | 非 `SH1106`（SH1106 存在 2px 列偏移） |
| **分辨率与色彩** | `128 × 64` 单色**白色** | 非黄蓝双色屏 / 非彩色 TFT |
| **接口与引脚** | 4 针 **软件 I²C**（`VCC=3.3V`, `GND`, `SCL=PB8`, `SDA=PB9`） | 非 7 针 SPI |
| **I²C 设备地址** | 7 位 `0x3C`（8 位写地址 `0x78`） | 部分模块背面丝印标 `0x78` |
| **驱动与预审绑定** | `OledUi` 整帧双缓冲 + `oled_preview.py` `128×64` 校验 | 汉字 `16×16`、ASCII `6×8` / `8×16` |

### 三类主控板形态一键适配（[完整适配指南](docs/ADAPTATION_GUIDE.md)）

| 硬件形态 | 推荐配置文件 | 核心差异与适配动作 |
|---|---|---|
| **A. 最小系统板 + 面包板（直插 OLED）** | `njupt_breadboard_c8t6.json`（**默认**） | 零配置开用；自动保护被 OLED 遮挡的 `PB3～PB7` 与 `TIM4`，拦截 `C8` 缺失外设 |
| **B. 一体化学习板 / 飞线 OLED 面包板** | `learning_board_c8t6.json` | 复制到根目录 `board_profile.json`：放开 `PB5～PB7` 与 `TIM4`，仍拦截 `SWD/JTAG/PB2` 与片内 DAC |
| **C. 大容量开发板（`STM32F103RCT6/ZET6`）** | `stm32f103rc_hd.json` | 复制到根目录 `board_profile.json`：放开片内 `DAC` 与 `TIM6/TIM7`，Keil 同步切换 `HD` 启动文件 |

> [!TIP]
> **🛠️ 仓库二次改造、扩展与定制优化专栏**：想让你和你的 AI Agent 一起针对自己的开发板、屏幕、外设或端侧小模型痛点深度改造本仓？请直达 **[使用者 & AI Agent 协同二次改造专栏](docs/CUSTOMIZE_WITH_YOUR_AI.md)**（含 5 条改仓铁律与 6 大场景一键 Prompt）。

<!-- 如需展示你自己的主板俯拍图，保存为 docs/assets/board_topview.jpg 并取消下行注释：
![主板与面包板俯拍图](docs/assets/board_topview.jpg)
-->

---

## 🔄 四、系统架构与 90 分钟考场闭环

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow_dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/workflow_light.svg" />
    <img alt="90 分钟全断网考场受控闭环架构图" src="docs/assets/workflow_dark.svg" width="100%" />
  </picture>
</p>

> [!TIP]
> **流程设计心法**：在 `PLAN` 会话**直接一次性输入完整全部题目**统盘规划并落盘 `ARCH.md`，随后每做 1 个任务新开 1 个空白 `DO` 会话——配合 **≥ 64k 上下文**（能高则高），彻底避免触发 `compact`（上下文压缩）浪费宝贵的 90 分钟考场时间。

<details>
<summary><b>🖼️ 点击展开：内置 10 套 OLED 排版蓝图 1:1 像素级预览</b></summary>

![OLED 排版蓝图预览](examples/oled_blueprints_sheet.png)

</details>

---

## 🚀 五、5 分钟快速上手

### 🤖 方式 A：交给联网 AI Agent 一键完成全部安装与配置（推荐）

如果你手头有**可联网且支持终端命令的 AI Agent**（如 Antigravity、Claude Code、Codex、Cursor、Windsurf 等），直接把下面这段指令发给它即可全自动完成克隆、依赖安装、硬件适配、Keil 探测、模型推荐与烟雾编译验收：

```text
请帮我部署并配置 GitHub 开源工作站：https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation
依次完成以下步骤，每步给出实际运行结果：
1. git clone 该仓库到合适目录，安装 requirements.txt，并运行 python -X utf8 scripts/run_tests.py 验证 7 套宿主回归全绿；
2. 自动探测本机 Keil UV4.exe 路径（如不在默认路径请帮我配置或提示设置 KEIL_UV4）；
3. 询问我的硬件形态（A. 面包板直插 PB8/PB9 OLED / B. 一体化学习板或飞线 OLED / C. 大容量 RCT6），帮我把对应 board_profiles/*.json 复制为根目录 board_profile.json；
4. 检测本机 GPU 显存与系统内存，对照 docs/MODEL_BENCHMARK_AND_PC_GUIDE.md 给出最匹配的端侧离线模型量化与 Bionic 参数建议（若本机已装 Bionic，顺便运行 tools/check_bionic_ready.py 体检）；
5. 运行 python -X utf8 tools/start_exam.py --name setup-smoke --extras all --no-clip 生成烟雾工程，进入 work/setup-smoke 运行 python -X utf8 verify_step.py 验通真实 Keil 编译（验完删除 work/setup-smoke 保持仓库干净），最后汇报“断网即战”状态。
```

### 🛠️ 方式 B：手动 5 分钟部署

#### Step 1：获取仓库
- **Git 用户**：
  ```bash
  git clone https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation.git
  cd NJUPT-STM32-Offline-AI-Workstation
  ```
- **新手直接下载**：前往右侧 **[Releases (v1.2.0)](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/releases)** 下载完整源码 ZIP 解压即可。

#### Step 2：安装依赖并验证本地回归（无需 Keil 也能跑通）
```bash
pip install -r requirements.txt
python -X utf8 scripts/run_tests.py
```

#### Step 3：（可选）按你的硬件形态选择配置
```powershell
# 若你使用一体化学习板，或 OLED 采用杜邦线飞线（未遮挡 PB5~PB7）：
Copy-Item board_profiles\learning_board_c8t6.json board_profile.json
```

#### Step 4：开考三步命令
```bash
# 1. 创建新题工程（按需勾选外设积木，全选可加 --extras all）
python -X utf8 tools/start_exam.py --name 2027_exam

# 2. 在 Bionic / 本地 AI 中打开 work/2027_exam，按 CONTEST_PLAYBOOK.md 依次执行 PLAN -> 确认 -> DO

# 3. 每次改完代码运行一键验收（ARMCC 编译 + 硬件审计 + 自动更新 WIRING.md）
cd work/2027_exam
python -X utf8 verify_step.py
```

#### Step 5：（可选）增强资料与离线串口助手
- **ST 官方手册离线全文检索**：按 [knowledge/official/README.md](knowledge/official/README.md) 下载 PDF 后运行 `pdf_lookup.py index`；
- **南邮校徽 OLED 图标**：按 [knowledge/assets/README.md](knowledge/assets/README.md) 放入 `njupt_logo.png` 启用 `--icon njupt`（未放图自动降级矢量盾牌）；
- **推荐离线串口助手**：开源单文件工具 `Conductance-lab/SerialWeb`（AGPL-3.0，未内置在本仓）、`SSCOM` 或 `VOFA+`。

---

## 🧰 六、核心积木库、真题汇编与防烧铁律

> 📚 **考纲与真题直达**：**[南京邮电大学电赛校初选考试范围与历年真题汇编（2024–2027）](docs/PAST_EXAMS_AND_SYLLABUS.md)**（含官方 9 大考察范围、2024/2025/2026 评分标准表与原图、以及 2027 实战复盘）

### 25 个防坑 SPL C 积木（`modules/contest-kit/`）

| 类别 | 模块名 | 核心防坑设计 |
|---|---|---|
| **显示与交互** | `OledUi` / `Key` / `RgbLed` / `Buzzer` / `KeyMatrix` | 整帧双缓冲防闪、20ms 消抖+单击/双击/长按、共阳 RGB 软 PWM、4×4 矩阵 |
| **串口与命令** | `CmdParser` / `SerialFmt` / `Uart2` | CR/LF 与 20ms 空闲断帧、内置 `HexFrame` 二进制帧、定点格式化 |
| **调度与存储** | `TaskFrame` / `SoftTimer` / `FlashStore` / `MathKit` | 非阻塞轮询框架、回绕安全软定时、末页掉电保存、定点 PID/卡尔曼/RMS |
| **采集与传感** | `AdcSimple` / `Capture` / `FreqCap` / `DualCap` / `Ultrasonic` / `Dht11` / `Encoder` | 5 点中值+跳变门控抗飞点、搜锁/稳态双超时、ADC1+TIM3+DMA 示波采集 |
| **输出与波形** | `PwmOut` / `Breath` / `PulseGen` / `Servo` / `Motor` / `PhaseSync` / `WaveGen` | 定数脉冲串、同频移相跟随、**64 点 DDS 任意波（PWM+RC / SPI DAC）** |

<details>
<summary><b>⚡ 点击展开：南邮同款散件 & 实验室仪器 8 条防烧铁律</b></summary>

1. **共阳 RGB 禁止只在 `COM` 串 1 颗电阻**：红灯压降约 1.9V 会钳死公共点，导致绿/蓝灯被抢灭、白灯变红；`R/G/B` 必须各串独立限流电阻。
2. **信号发生器 `DG1032Z` 必切 `High Z`**：`Utility → ChannelSet → OutputSet → Imped → High Z`，否则 `50Ω` 默认负载直连高阻 `PA4` 会导致电压翻倍，直接烧引脚！
3. **信号发生器防负压设法**：用 `HiLevel = 3.0V`、`LoLev = 0.0V` 直推 STM32 单极性 ADC，入口串 `1kΩ` 保护电阻。
4. **示波器 `MSO5104` 必开 `DC` 耦合**：测 0～3.3V 单极性波形选 `AC` 耦合会滤掉直流偏置，产生负压假象；核对 `1X / 10X` 探头衰减比。
5. **直流电源 `SPD3303X-E` 严禁误开 `Series` 串联模式**：必须确认 `Independent` 独立输出，空载调准电压限流再接板。
6. **黑色 `V225` DHT11 丝印陷阱**：背面 `G N D V` 不是 `GND+V`，而是 `G=GND, N=NC, D=DATA, V=VCC`。
7. **4×4 矩阵键盘倒拿反序**：黄色排针朝上为 `R1..R4 C1..C4`，朝下倒拿顺序完全相反，插线前务必认丝印。
8. **`CH340` USB-TTL 悬空 `VCC`**：由 ST-Link 统一供 `3.3V` 时，`CH340` 只接 `TX/RX/GND`，`VCC` 悬空防倒灌。

完整实操档案见 [knowledge/my-hardware.md](knowledge/my-hardware.md) 与 [knowledge/lab-instruments.md](knowledge/lab-instruments.md)。

</details>

<details>
<summary><b>📁 点击展开：仓库完整目录结构与可扩展切入点</b></summary>

```text
NJUPT-STM32-Offline-AI-Workstation/
├── board_profiles/          # 多板型预设（面包板直插 / 学习板飞线 / 大容量RCT6）
├── modules/contest-kit/     # 25 个防坑标准库 SPL C 积木源码
├── templates/f103c8-spl/    # Keil MDK 5 (ARMCC 5.06u7 / SPL) 工程母版
├── tools/                   # 开题、OLED预览、硬件审计、自动接线单、Keil编译工具
├── knowledge/               # 芯片约束、散件档案、实验室仪器、OLED布局规范
├── bionic/                  # 离线 AI 客户端配置与 Router Skill
├── docs/                    # 2027 复盘、多板型适配、二次改造专栏、三模型基准、考纲真题
├── tests/                   # 7 套宿主回归测试（含 MSVC C 积木行为测试）
├── scripts/run_tests.py     # 一键全量测试入口
└── CONTEST_PLAYBOOK.md      # 90 分钟考场一页纸流程卡
```

</details>

---

## 📦 七、Releases 下载、使用寄语与合规声明

> [!TIP]
> **写在最后：因人而异，酌情改造**
>
> - **没有唯一标准答案**：每个人的板型/散件拼装、电脑显存与端侧模型、调试习惯各不相同，本仓具体参数仅供参考。
> - **框架能帮你少走弯路**：`阶段卡分治` + `OLED 像素预审` + `硬件硬门禁` + `标准库积木` 这套底座设计，能帮你避开绝大多数低级返工坑。
> - **二次打磨发挥最大威力**：请结合自身软硬件条件酌情修改、持续优化，更快、更稳、更好地完成南邮电赛校初选（单片机方向）！

- **Releases 资产**：[Releases 页面](https://github.com/Whitopus/NJUPT-STM32-Offline-AI-Workstation/releases) 提供完整源码包与轻量考前速查包 `NJUPT-STM32-Contest-CheatSheet-v1.2.0.zip`（含一页纸流程卡、硬件/仪器防烧档案、考纲真题汇编、三模型调参指南、多板型适配与 AI 二次改造专栏）。
- **开源协议**：本项目自研工具、积木与文档采用 [MIT License](LICENSE)；第三方库（ST SPL / ARM CMSIS 等）归属详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **合规声明**：本项目仅用于**校内电赛合规离线备赛与嵌入式工程学习**，请严格遵守当届竞赛组委会关于自带模板与离线工具的参赛规定。
