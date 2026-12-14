# Bionic 接入配置与断网演练指南（Qwen4-35B-A3B 实机定案）

> **考场实战总说明**：见 [CONTEST_PLAYBOOK.md](../CONTEST_PLAYBOOK.md)

## 1. 本机实测模型与参数定案

- **主力模型**：`Qwen4-35B-A3B-UD-Q4_K_M`（位于 `<你的本地模型目录>\Qwen4-35B-A3B-GGUF\`，同目录含视觉投影 `mmproj-F32.gguf`；亦可使用其他支持工具调用且上下文建议 ≥ 64k 的本地 GGUF 模型）
- **实测安全参数**（可通过 `py -X utf8 tools/check_bionic_ready.py` 一键核验）：
  - `contextLength ≥ 65536`（**建议不低于 64k、能高则高**：64k 基本无压缩，128k 基本完全不压缩；结合硬件与 KV `q8_0` 等参数权衡，避免触发 `compact` 浪费时间）
  - `reasoning.budgetTokens = 4096`（`checked = true`）
- **显存原则**：Bionic 仅加载 `Qwen4-35B-A3B-UD-Q4_K_M` 单模型，切勿同时挂着 `Qwen3.6` 或 `Qwen3.8` 挤占显存。

## 2. 一次接入配置（开赛前完成）

1. 先运行 `py -X utf8 tools/start_exam.py` 生成工程目录 `work/<题名>`。
2. 在 Bionic 点击 **New Project**，工作目录指向 **`work/<题名>`**（不要指到工作站根目录，避免上下文被无关目录污染）。
3. 打开 **Allow coding / 本机终端工具权限**，模型选择 Local 中的 **`Qwen4-35B-A3B-UD-Q4_K_M`**。
4. 极薄路由与 5 大神器自动触发已由 `start_exam.py` 内置在工程 `.agents/skills/stm32-contest-router/SKILL.md`，**无需手动粘贴 System Prompt**；赛前请在 Bionic **Settings → Skills** 关闭旧版 `stm32-*` 全局 Skill 避免冲突。

## 3. 阶段卡路由与会话寿命管理

- **会话 1（`PLAN`）**：**直接一次性输入完整全部题目**，读 `cards/PLAN.md` 统盘规划，留档 `TASK_SPEC.md`、生成 `oled_preview.png`、输出验收表/列宽表/歧义清单/接线表，等用户回复 `确认：全按推荐` 后写入 `ARCH.md` 即停。
- **会话 2/3/4（`DO`）**：**每做 1 个任务新开 1 个全新空白会话**（与 `≥ 64k` 上下文配合彻底避免 `compact` 浪费考场时间），读 `cards/DO.md`，只实现指定任务，改完只跑 `py -X utf8 verify_step.py`（要求 `KEIL: ok=True, errors=0, warnings=0` 且 `HW_AUDIT: exit=0`）。
- **排障/换脚（`FIX` / `REWIRE`）**：读 `cards/FIX.md`，按“操作 → 实板现象 → 预期”最小修复或安全换脚。

## 4. 真实断网验收步骤

1. 物理断开 Wi-Fi 与有线网，重启或打开 Bionic。
2. 运行 `py -X utf8 tools/check_bionic_ready.py` 确认 `65536 / 4096` 绿灯。
3. 用 `start_exam.py` 建一个演练工程，在 Bionic 中跑通一次 `PLAN` → `确认：全按推荐` → 新会话 `DO` → `verify_step.py` 全绿，确认全程零网络请求。
