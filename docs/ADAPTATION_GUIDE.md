# 硬件形态、学习板、AI 模型与积木扩展指南

> [!TIP]
> **AI 协同改造**：若想直接交给你的 AI Agent 按场景自动改造本仓（换屏、加积木、加固阶段卡或迁移客户端），请阅读 **[仓库二次改造、扩展与定制优化专栏](CUSTOMIZE_WITH_YOUR_AI.md)**。

> [!NOTE]
> **软件库前提说明**：本仓库全部工程模板与 25 个 C 积木均基于 **STM32F10x 标准外设库（SPL）** 编写，**非 HAL 库**，不可直接混用 HAL API；使用 HAL 库的同学可仅借鉴本仓的阶段卡流程、`oled_preview.py` 与硬件/仪器防烧文档。

> [!WARNING]
> **换屏须知（默认 0.96" 4 针白色 SSD1306 OLED）**：本仓默认绑定 `SSD1306` 驱动、`128×64` 单色白色、4 针软件 I²C（`SCL=PB8`, `SDA=PB9`）、7 位地址 `0x3C`（写地址 `0x78`）。**若有意更换其他屏幕**（如 1.3" `SH1106`、7 针 SPI OLED、黄蓝双色屏、TFT/LCD 或更改 I²C 引脚），请自行调整 `templates/f103c8-spl/Hardware/OLED.c/.h`、`modules/contest-kit/OledUi.c/.h`、`tools/oled_preview.py` 与 `knowledge/my-hardware.md`。

本工作站默认按作者实考的 **「STM32F103C8T6 最小系统板 + 面包板散件拼装（OLED 直插 PB8/PB9 遮挡 PB3~PB7）」** 配置。如果你使用的是**飞线 OLED**、**一体化学习板**或**大容量 F103 开发板**，只需 1 分钟即可完成无缝适配。

---

## 一、三类硬件形态快速切换

仓库内置 `tools/board_profile.py` 与 `board_profiles/` 三套预设。**生效优先级**：`--profile 参数` → 环境变量 `STM32_BOARD_PROFILE` → 仓库根目录 `board_profile.json` → 内置默认考场配置。

### 形态 1：最小系统板 + 面包板散件拼装
- **OLED 直插 `PB8/PB9`（与作者一致）**：**零配置直接开用**（默认启用 `board_profiles/njupt_breadboard_c8t6.json`）。
- **OLED 用杜邦线飞线连接（未遮挡 `PB3~PB7`）**：
  ```powershell
  Copy-Item board_profiles\learning_board_c8t6.json board_profile.json
  ```
  放开 `PB5~PB7` 与 `TIM4` 限制，仍严格拦截 `SWD/JTAG/PB2/PC14` 与 `C8` 缺失外设（如片内 DAC）。
- **共阴 RGB 灯珠（公共脚接 GND）**：在业务代码调用 `RgbLed_Init(..., active_low=0U)`（默认共阳为 `1U`）。

### 形态 2：一体化学习板 / 扩展底板（正点原子 / 野火 / 校内发板）
1. **放开 `PB5~PB7` 遮挡限制**：
   ```powershell
   Copy-Item board_profiles\learning_board_c8t6.json board_profile.json
   ```
2. **登记你的板载固定外设引脚**：打开 `knowledge/my-hardware.md`，在开头写明你板子上已经焊死的 LED、按键、蜂鸣器或 Flash 引脚，这样 AI 在 `PLAN` 阶段查库时会自动避开板载冲突脚。

### 形态 3：大容量 `STM32F103RCT6 / ZET6` 开发板
1. **启用大容量板型配置**（放开片内 `DAC` 与 `TIM6/TIM7` 检查）：
   ```powershell
   Copy-Item board_profiles\stm32f103rc_hd.json board_profile.json
   ```
2. **Keil 工程同步切换**：在 Keil MDK 中将 `templates/f103c8-spl/Project.uvprojx` 的器件改为对应型号，启动文件换为 `Start/startup_stm32f10x_hd.s`，全局宏 `STM32F10X_MD` 改为 `STM32F10X_HD`。

---

## 二、本地 AI 客户端与模型适配

本工作站通过工程内 `.agents/skills/stm32-contest-router/SKILL.md` 与 `cards/` 阶段卡驱动，**不绑定单一 AI 客户端**：
- **Bionic / LM Studio**（断网实考方案）：推荐 `Qwen4-35B-A3B-UD-Q4_K_M`（`contextLength = 65536`，`reasoning.budgetTokens = 4096`），可用环境变量 `BIONIC_MODEL_CFG` 指定自定义模型配置文件路径，详见 [bionic/SETUP.md](../bionic/SETUP.md)。
- **Claude Code / Codex / Cursor / 其他支持终端工具的 Agent**：直接打开 `work/<题名>` 目录，按 `CONTEST_PLAYBOOK.md` 的 `PLAN -> 确认 -> DO -> FIX` 口令交互即可。

---

## 三、Keil 路径与环境变量速查

| 环境变量 | 用途 | 示例 |
|---|---|---|
| `KEIL_UV4` | 指定非默认盘符的 Keil `UV4.exe` | `set KEIL_UV4=E:\Software\Keil_v5\UV4\UV4.exe` |
| `STM32_BOARD_PROFILE` | 临时切换硬件板型 JSON | `set STM32_BOARD_PROFILE=board_profiles\learning_board_c8t6.json` |
| `BIONIC_MODEL_CFG` | 指定本地模型默认参数 JSON 路径 | `set BIONIC_MODEL_CFG=D:\AI\qwen.json` |

---

## 四、扩展第 26 个 C 积木（开发者指引）

1. 在 `modules/contest-kit/` 新增 `MyMod.h` / `MyMod.c`（遵循无阻塞 `Delay_ms` 与显式 `Init` 风格）；
2. 在 `tools/new_delivery.py` 的 `ALL_KIT_MODULES` 与 `KIT_API_SECTIONS` 注册模块与精简原型；
3. 在 `tools/start_exam.py` 的 `EXTRA_MENU` 与 `tools/kit_card.py` 添加菜单项与别名；
4. 在 `tests/test_contest_kit_host.py` 补充宿主 C 单元测试，运行 `py -X utf8 scripts/run_tests.py` 验证全绿。
