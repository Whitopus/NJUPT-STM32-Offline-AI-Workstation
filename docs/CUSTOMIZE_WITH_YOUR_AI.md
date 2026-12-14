# 仓库二次改造、扩展与定制优化专栏（使用者 & AI Agent 协同手册）

> [!TIP]
> **核心理念：考前用强模型造护栏，考场用端侧小模型稳输出**
> 本仓库不是“一成不变的黑盒模板”，而是一套**可被你和你的 AI Agent 共同迭代打磨的工程底座**。考前你可以借助联网强模型（如 Claude / Gemini / ChatGPT 等）按你的开发板、屏幕、外设和端侧小模型习惯改造本仓；到考场完全断网后，端侧小模型就能直接享受到你亲手加固过的零踩坑流水线。

---

## 一、先交给你的 AI Agent：仓库架构速览与 5 条改仓铁律

在让 AI 动手修改任何代码前，请先让它了解以下核心文件职责与验收红线：

| 模块 / 文件 | 职责说明 | 修改后必跑验收 |
|---|---|---|
| `tools/board_profile.py` & `board_profiles/` | 多板型开关（`oled_blocks_pb5_pb7`、`has_onchip_dac`、`rgb_active_low`） | `py -X utf8 tests/test_board_profile.py` |
| `tools/stm32_hw_audit.py` | 静态硬件红线审计（冲突脚、漏 Init、DMA/TIM 撞车、缺失外设） | `py -X utf8 tests/test_contest_kit_host.py` |
| `tools/wiring_guide.py` | 从 `User/*.c` 自动解析并生成实物接线单 `WIRING.md` | `py -X utf8 tests/test_workflow_cards.py` |
| `tools/new_delivery.py` | 阶段卡（`PLAN/DO/FIX`）、`KIT_API.md` 与 `verify_step.py` 生成器 | `py -X utf8 tests/test_workflow_cards.py` |
| `tools/oled_preview.py` & `gen_oled_*.py` | OLED 1:1 像素碰撞预审、自动字模与矢量图标生成 | `py -X utf8 tests/test_oled_tools.py` |
| `modules/contest-kit/` | 25 个纯标准库 SPL（非 HAL）防坑 C 积木 | `py -X utf8 tests/test_contest_kit_host.py` |
| `templates/f103c8-spl/` | Keil MDK 5 (`ARMCC 5.06u7`) 工程母版 | `start_exam.py` + `verify_step.py` |

### 5 条改仓铁律（直接贴给你的 AI）
1. **守住阶段卡字符预算**：修改 `tools/new_delivery.py` 中的 `PLAN/DO/FIX` 或 `KIT_API` 后，必须通过 `test_workflow_cards.py` 的字符上限断言（防止撑爆端侧小模型上下文）。
2. **严守 ARMCC 5.06u7 C89 零警告规范**：所有 `modules/contest-kit/` 积木必须兼容 C89（变量声明在作用域顶部、无 `//` 外越界隐式强转），改完必跑 `test_contest_kit_host.py`。
3. **优先走 `board_profile.json` 保持向下兼容**：新增板型差异开关时，不破坏内置默认配置，确保 7 套既有回归 100% 绿灯。
4. **动工程母版必验真 Keil 编译**：修改 `templates/f103c8-spl/` 后，必须用 `start_exam.py --name smoke --extras all --no-clip` 生成隔离工程并跑通 `verify_step.py`（`0 Error / 0 Warning`）。
5. **封板前全量回归**：每次改造结束，统一执行 `python -X utf8 scripts/run_tests.py`，确认 **7/7 套件全部 PASS** 再投入备赛。

---

## 二、6 大高频改造场景（含直接复制给 AI 的 Prompt）

### 场景 1：适配你自己的开发板 / 一体化学习板 / 大容量芯片（`RCT6 / ZET6`）
- **适用情况**：你的板子焊死了板载 LED/按键/蜂鸣器，或使用 `STM32F103RCT6`（带片内 DAC 与 `TIM6/TIM7`）。
- **涉及文件**：`board_profile.json`、`knowledge/my-hardware.md`、`templates/f103c8-spl/Project.uvprojx`。
- **直接复制给 AI 的指令**：
  ```text
  请帮我把当前工作站适配到我的个人开发板：
  1. 我的主控型号是：<例如 STM32F103RCT6 / 正点原子 Mini 板>；
  2. 我板载已固定的外设引脚有：<例如 LED0=PA8, KEY0=PC5, BEEP=PB8>；
  3. 请基于 board_profiles/ 为我生成根目录 board_profile.json，更新 knowledge/my-hardware.md 的固定占用表，并在 stm32_hw_audit.py / wiring_guide.py 中加入我的板载冲突提示；
  4. 改完后运行 python -X utf8 scripts/run_tests.py 验证全绿。
  ```

### 场景 2：更换屏幕（1.3" `SH1106` / 7 针 SPI OLED / 黄蓝双色 / TFT 彩屏）
- **适用情况**：你手头不是本仓默认的 **0.96" 4 针白色 `SSD1306`（软件 I²C `PB8/PB9`, `0x3C`）**。
- **涉及文件**：`templates/f103c8-spl/Hardware/OLED.c/.h`、`modules/contest-kit/OledUi.c/.h`、`tools/oled_preview.py`、`knowledge/my-hardware.md`。
- **直接复制给 AI 的指令**：
  ```text
  我打算把默认屏幕更换为：<例如 1.3 寸 4 针 SH1106 I2C OLED，引脚改为 PB10/PB11 / 7 针 SPI OLED / ST7735 彩屏>。
  请帮我完成以下改造：
  1. 修改 templates/f103c8-spl/Hardware/OLED.c/.h 与 OledUi 中的初始化命令、显存偏移（如 SH1106 的 2px 列偏移）与引脚定义；
  2. 同步更新 tools/oled_preview.py 的画布尺寸与 tools/stm32_hw_audit.py / wiring_guide.py 的引脚占用检查；
  3. 更新 knowledge/my-hardware.md 并运行 python -X utf8 scripts/run_tests.py 与 Keil 烟雾编译验证。
  ```

### 场景 3：新增你的第 26+ 个外设 C 积木（如 `MPU6050`、`DS18B20`、步进电机、外部 SPI DAC）
- **适用情况**：你需要提前把某个高频传感器或执行器封装成防坑标准库（SPL）积木。
- **涉及文件**：`modules/contest-kit/`、`tools/new_delivery.py`、`tools/start_exam.py`、`tools/kit_card.py`、`tests/test_contest_kit_host.py`。
- **直接复制给 AI 的指令**：
  ```text
  请按 modules/contest-kit/ 的标准库 SPL（非 HAL）与 C89 零警告规范，为我新增第 26 个积木：<例如 Mpu6050>：
  1. 在 modules/contest-kit/ 新建 .h/.c（禁止在轮询中调用阻塞 Delay_ms）；
  2. 注册到 tools/new_delivery.py（ALL_KIT_MODULES 与 KIT_API_SECTIONS，注意不要超出 7 项字符预算）、tools/start_exam.py（EXTRA_MENU）和 tools/kit_card.py；
  3. 在 tests/test_contest_kit_host.py 补充宿主 C 单元测试，并跑通 python -X utf8 scripts/run_tests.py 与真实 Keil 烟雾编译。
  ```

### 场景 4：针对你的端侧小模型（8B～35B）反向加固阶段卡与审计规则
- **适用情况**：平时演练时，发现你的端侧小模型总是重复犯同一个错误（例如：总爱在 `DO` 阶段漏写某句初始化、或总是算错某个定点数缩放）。
- **涉及文件**：`tools/new_delivery.py`（`CARD_PLAN_MD` / `CARD_DO_MD` / `CARD_FIX_MD`）、`tools/stm32_hw_audit.py`。
- **直接复制给 AI 的指令**：
  ```text
  这是我的端侧小模型在演练中反复踩坑的日志/现象：<粘贴报错或翻车描述>。
  请帮我做“护栏加固”：
  1. 在 tools/stm32_hw_audit.py 新增一条精准静态拦截规则（含 FAIL 提示与正确改法）；
  2. 若不超字符预算，在 tools/new_delivery.py 对应阶段卡补上 1 句高密度避坑提醒；
  3. 在 tests/test_contest_kit_host.py 与 tests/test_workflow_cards.py 补充正反例单测并跑通全部 7 套回归。
  ```

### 场景 5：迁移到其他 AI 客户端（Claude Code / Codex / Cursor / Ollama）
- **适用情况**：你不使用 LM Studio Bionic，而是使用其他支持终端工具的本地或云端 Coding Agent。
- **涉及文件**：`bionic/stm32-offline-workstation/SKILL.md`、`tools/new_delivery.py`。
- **操作建议**：将工程生成目录 `work/<题名>/.agents/skills/stm32-contest-router/SKILL.md` 的内容软链接或复制到你所用客户端的规则文件（如 `CLAUDE.md`、`AGENTS.md`、`.cursorrules`），即可无缝复用全套 `PLAN -> 确认 -> DO -> FIX` 阶段卡路由。若追求更极限的 MoE 本地推理吞吐，可将后端替换为 [Strata](https://github.com/Niko1221/Strata) 暴露的 OpenAI 兼容本地接口（`/v1/chat/completions`）对接各类 Coding Agent（详见 [MODEL_BENCHMARK_AND_PC_GUIDE.md](MODEL_BENCHMARK_AND_PC_GUIDE.md) 第七节）。

### 场景 6：考前自建「红队压测 + 计时模拟」闭环
- **操作建议**：拿 [PAST_EXAMS_AND_SYLLABUS.md](PAST_EXAMS_AND_SYLLABUS.md) 中的 2024～2026 真题，在断网状态下用 `start_exam.py` 建题限时 90 分钟实操一遍；每发现一处工具误报、漏报或 AI 规划耗时过长的环节，就按**场景 4**在考前修掉，把考场风险压到最低。

---

## 三、扩展切入点与回归验证速查表

| 我想改什么 | 改哪个文件 | 跑哪个命令验收 |
|---|---|---|
| 放开 `PB5～PB7` 或片内 `DAC` 限制 | `board_profile.json` | `py -X utf8 tests/test_board_profile.py` |
| 修改或新增静态硬件审计规则 | `tools/stm32_hw_audit.py` | `py -X utf8 tests/test_contest_kit_host.py` |
| 修改实物接线单生成模板 | `tools/wiring_guide.py` | `py -X utf8 tests/test_workflow_cards.py` |
| 调整 `PLAN / DO / FIX` 阶段卡提示词 | `tools/new_delivery.py` | `py -X utf8 tests/test_workflow_cards.py` |
| 调整 OLED 碰撞检测或字模工具 | `tools/oled_preview.py` / `gen_oled_*.py` | `py -X utf8 tests/test_oled_tools.py` |
| 全仓整体回归验证 | — | `py -X utf8 scripts/run_tests.py` |
