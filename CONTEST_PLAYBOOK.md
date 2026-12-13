# STM32 离线 AI 工作站 — 考场一页纸速查卡

> **完整端到端实战说明（从拿到纸质考卷第 0 分钟开始）**：见 [00_考场Bionic实战使用说明(从拿到纸质考卷开始).md](../../00_考场Bionic实战使用说明(从拿到纸质考卷开始).md)

## 1. 开机断网自检（PowerShell 7）
```powershell
cd <你的仓库根目录>
py -X utf8 tools/check_bionic_ready.py
```
确认：`contextLength = 65536`、`reasoning.budgetTokens = 4096 (checked=True)`、只加载 `Qwen4-35B-A3B-UD-Q4_K_M`、空闲显存充足。

## 2. 一键开新题（3 秒交互式，直接回车全装 22 积木）
- 拿卷只需看有没有示波器（`1` 或 `2`），`start_exam.py` 第 3 步直接回车默认全装 22 积木；在 Bionic 会话 1 直接 90% 照敲 + 10% 括号口述卷子里的图，发前 15 秒核对串口命令符号、指定中文/小数位与数字边界。
```powershell
py -X utf8 tools/start_exam.py
```
在 Bionic 新建项目指向 `work/<题名>`，**务必打开 Allow coding / 本机终端权限**，模型选 `Qwen4-35B-A3B-UD-Q4_K_M`。

## 3. 内置极薄路由与超短口令表（每做 1 个任务新开 1 个空白会话）

- 极薄路由与 5 大神器自动触发已内置 `.agents/skills/stm32-contest-router/SKILL.md`，**零手动配置**（万一未触发，句首加 `@stm32-contest-router`）：
```text
会话 1：PLAN：[90%照敲题面 + 10%括号口述附图]
签字  ：确认：全按推荐
会话 2/3/4：DO 只实现【任务 X】
排障  ：FIX：[做了什么操作 -> 实际看到什么 -> 预期是什么]
换脚  ：REWIRE：[原脚改新脚或冲突现象]
```

## 5. 常用离线工具速查
- **保姆级接线单（已全自动）**：`verify_step.py` 绿灯自动刷新 `WIRING.md`，新增/改脚/收尾时 AI 主动贴出（手动备选：`py -X utf8 ..\..\tools\wiring_guide.py .`）
- **按需查积木完整原型**：`py -X utf8 ..\..\tools\kit_card.py adc oled cmd math cap sync`（`--list` 看全表）
- **离线数学/分压/定时器/NTC 查表**：`py -X utf8 ..\..\tools\math_calc.py --help`
- **OLED 矢量图标 / 中文字模 / 1:1 预览**：`gen_oled_icon.py --icon shield|note|radar|tower|scope --size 24|32` | `gen_oled_font.py "中文" --out User\TitleFont.h` | `oled_preview.py oled_layout.json --sheet oled_preview.png --scale 3 --strict`
- **F103 / 蓝图 / 实物认脚 / 实验室仪器查证**：`py -X utf8 ..\..\tools\workstation.py lookup <关键词|蓝图|rgb|dht11|矩阵键盘|DG1032Z|MSO5104>`
- **6 本 ST 原厂手册秒搜（禁瞎猜）**：`py -X utf8 ..\..\tools\pdf_lookup.py search "<关键词>"` | 精读单页：`pdf_lookup.py page RM0008 224`
- **串口协议自动压测（纯被动可选）**：先断开本机串口助手（如 SerialWeb / SSCOM / VOFA+），单开空白会话发 `读 cards/UART_TEST.md`（底层调用 `uart_probe.py`，只测不改代码）

## 6. 固定接线禁区与核心顺位
- **禁用脚**：`PA13/PA14` (SWD)、`PA15/PB3/PB4` (JTAG)、`PB2(BOOT1)`、**`PB5/PB6/PB7` 与 `TIM4`（被 OLED 物理遮挡）**、`PC14/PC15`、`PC13` (心跳灯)。
- **固定核心**：OLED (`PB8=SCL/PB9=SDA`)、串口 (`PA9/PA10, 115200, CH340 VCC 悬空`)、按键 (`PA7`, 多键顺位 `PA7/PB11/PA5/PB12`)、无源蜂鸣 `PA6`（示波器/电机题改 `PA1`）、有源 `PB12`、正赛共阳 RGB `PB0/PB1/PB10`，`COM=3.3V`，低电平亮，`active_low=1U`，三色各串限流电阻、HC-SR04 单路 `PB13/PB14`（有键盘改 `PA5/PB11`，双探头 `CH0=PB13/PB14, CH1=PB12/PB11`，Echo 必接 FT 脚）、4×4 矩阵键盘 (`PB12..15+PA0..3`)、舵机 `PA0`、ADC `PA4`。
