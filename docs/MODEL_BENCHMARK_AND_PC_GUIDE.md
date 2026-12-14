# 本机配置、三模型实测对比与全档位电脑调参指南

> [!NOTE]
> 以下速率、资源占用与正确率均为作者单机环境下基于 **LM Studio Bionic** 真实服务日志（2026-11-30 ~ 2026-12-13，共 3,100+ 轮推理样本）的实测记录，受显卡驱动、笔记本散热模式、上下文长度与题面复杂度影响，**仅作选型与调参参考**。

---

## 一、官方入口与快捷跳转

| 项目 | 链接 | 说明 |
|---|---|---|
| **Qwen4 官方 GitHub** | [github.com/QwenLM/Qwen4](https://github.com/QwenLM/Qwen4) | Qwen4 官方开源仓库与技术说明 |
| **Qwen4-35B-A3B GGUF (Unsloth)** | [huggingface.co/unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) | 作者实考主力模型 `UD-Q4_K_M`（含 `mmproj-F32.gguf`） |
| **Qwen4 本地部署指南 (Unsloth)** | [unsloth.ai/docs/models/qwen4](https://unsloth.ai/docs/models/qwen4) | 官方推荐的 `llama.cpp` / 量化档位与硬件建议 |
| **LM Studio 官网** | [lmstudio.ai](https://lmstudio.ai) | 本地大模型运行时与桌面客户端 |
| **LM Studio Bionic 文档** | [lmstudio.ai/docs/bionic](https://lmstudio.ai/docs/bionic) | 本工作站使用的本地编码 Agent 客户端文档 |
| **LM Studio GitHub** | [github.com/lmstudio-ai](https://github.com/lmstudio-ai) | 官方 CLI (`lms`) 与公开生态仓库 |
| **Strata (MoE 加速引擎)** | [github.com/Niko1221/Strata](https://github.com/Niko1221/Strata) · [stratallm.org](https://stratallm.org) | 面向显存受限 MoE 分层缓存的进阶本地推理引擎（OpenAI API 兼容） |

---

## 二、作者本机完整配置（实测基准平台）

| 硬件 / 软件 | 具体型号与规格 |
|---|---|
| **CPU** | `Intel Core Ultra 9 275HX`（24 核 24 线程，基准 2.70 GHz，L2 40.0 MB，L3 36.0 MB） |
| **内存 (RAM)** | `32.0 GB DDR5-6400 MT/s`（双通道 SODIMM，Windows 可见 31.4 GB） |
| **独显 (GPU)** | `NVIDIA GeForce RTX 5070 Ti Laptop GPU`（**12.0 GB 专用 VRAM** / 12,227 MiB） |
| **存储 (SSD)** | `SAMSUNG MZVLC1T0HFLU-00BL2`（1 TB NVMe SSD） |
| **系统与工具链** | Windows 11 + LM Studio Bionic + Keil MDK 5 (`ARMCC 5.06u7`) |

---

## 三、三款本地模型在本机 Bionic 上的实测对比

统计周期：**2026-11-30 ~ 2026-12-13**，数据直接提取自本机 `bionic/server-logs` 真实推理日志（过滤 `<20` token 的极短响应）：

| 对比维度 | **`Qwen4-35B-A3B`** (`UD-Q4_K_M`, 主力) | **`Qwen3.6-35B-A3B`** (`UD-Q4_K_M`) | **`Qwen3.8-27B`** (`Q4_K_M`) |
|---|---|---|---|
| **模型架构** | MoE（35B 总参 / **3B 激活**） | MoE（35B 总参 / **3B 激活**） | Dense（密集 **27B**） |
| **磁盘占用** | 双分片 `22.04 + 10.73 = 32.77 GB`（+`mmproj 1.66 GB`） | 主体 `20.61 GB` + `mmproj 1.66 GB`（整包约 `23.92 GB`） | 主体 `15.66 GB` + `mmproj 0.87 GB`（同系整包约 `17.74 GB`） |
| **有效样本量** | **1,855** 轮生成 / **1,913** 轮 Prompt / **19** 次加载 | **1,245** 轮生成 / **1,265** 轮 Prompt / **36** 次加载 | **26** 轮生成 + 专项压测 / **7** 次加载 |
| **加载速度（中位数）** | **10.0 s**（8.0–19.0 s） | **17.0 s**（11.0–26.0 s） | **11.0 s**（8.0–19.0 s） |
| **Prompt Prefill（中位数）** | **199.9 tok/s**（峰值 303.2 tok/s） | **187.3 tok/s**（峰值 460.0 tok/s） | **51.0 tok/s**（短缓存峰值 263.2 tok/s） |
| **Token Decode（中位数）** | **49.3 tok/s**（P25–P75：`46.2–52.4`，峰值 **67.3 tok/s**） | **49.1 tok/s**（P25–P75：`43.1–54.5`，峰值 62.7 tok/s） | **9.3 tok/s**（P25–P75：`8.4–9.8`，峰值 12.5 tok/s） |
| **MTP 投机解码** | 开启（`max=3`）：中位接受率 **48.6%**，均连猜 **2.46 tok/步** | 未启用 | 开启（`offloadRatio≈0.49`）：接受率 **47.6%** |
| **实测上下文** | `65,536`（考场稳态）/ 最高 `98,304`（KV `q8_0`） | `65,536`（最高 `131,072`） | `32,768` |
| **综合评价** | **考场主力**：加载快、工具调用与长程一致性最好 | 速度接近 Qwen4，但加载慢约 70%，复杂排版遵循度略弱 | 超过 12 GB 显存拆半落内存后受限于 DDR5 带宽，速度仅为 MoE 的 **1/5** |

> **为什么 12 GB 显存笔记本首选 MoE 35B-A3B？**  
> Dense 27B 权重超过 12 GB 显存后，约一半层数必须留在系统内存中，每生成一个 token 都要扫过全部 27B 参数，受限于 DDR5 内存带宽只能跑到 `~9.3 tok/s`；而 `Qwen4-35B-A3B` 每次仅激活 **3B** 参数，配合 **CPU 专家卸载（`0.82`）+ MTP 投机解码**，在 12 GB 显存上即可稳跑 **`~49.3 tok/s`**，完全满足 90 分钟考场的多轮迭代节奏。

---

## 四、系统资源占用、任务平均耗时与调参后正确率

1. **系统资源占用（单模型独占实测快照）**：
   - **显存 (VRAM)**：满载约 **11.0–11.5 / 12.0 GB**（实测快照 `11,272 / 12,227 MiB`，约 92%）。**严禁同时加载两个大模型**，否则直接爆显存或掉速。
   - **内存 (RAM)**：Windows 可见 `31.4 GiB`，MoE 专家常驻内存后系统总占用约 **80%–85%**（剩余可用约 `4.9 GiB`），考前建议关闭无关浏览器标签。
2. **任务平均耗时（基于 12/11–12/13 真实工作日志窗口）**：
   - **`PLAN` 阶段**（读题 + `oled_preview --strict` 绿图 + 导出字模 + `ARCH.md`）：一般题 **6–12 分钟**，四页复杂示波器综合题 **12–18 分钟**；
   - **单任务 `DO`**（编码 + `verify_step.py` 验收）：**5–10 分钟 / 题**；
   - **整卷 3～4 题闭环**：约 **30–55 分钟**，可为最后接示波器/信号发生器实测留足缓冲时间。
3. **调参 + 护栏后的工程正确率**：
   - 2026-12-10 ~ 12-13 共 **72 次真实 Keil ARMCC 5.06u7 编译**，**59 次达成 `0 Error, 0 Warning`**（单次编译全绿率 **81.9%**）；
   - 2027 届南邮校初选 90 分钟实考：**任务 1～3 全部一次验收满分**。

---

## 五、作者本机 `Qwen4-35B-A3B` 实考定案参数清单

| 类别 | 参数键 | 实考推荐值 | 作用说明 |
|---|---|---|---|
| **推理** | `temperature` | `1.0` | 保持官方推荐采样温度 |
| **推理** | `topKSampling` | `20` | 配合温度稳定代码输出 |
| **推理** | `reasoning.budgetTokens` | **`4096`（勾选）** | **核心防超时开关**：防止模型在思考链里无限打转耗尽 90 分钟考场时间 |
| **加载** | `autoFit` | `false` | 手动锁定卸载比例，避免自动拟合波动 |
| **加载** | `contextLength` | **≥ `65536`**（本机实测 `65536` / `98304`） | **建议不低于 64k、能高则高**：64k 基本无压缩，128k 基本完全不压缩；防 `compact` 浪费大量考场时间（结合硬件与 KV `q8_0` 等参数权衡） |
| **加载** | `offloadRatio` | `1.0` | 非专家主干层优先全放 GPU |
| **加载** | `numCpuExpertLayersRatio` | **`0.82`** | 将 82% MoE 专家层卸载到 DDR5 内存，保住 12 GB 显存不溢出 |
| **加载** | `kCacheQuantizationType` / `vCacheQuantizationType` | **`q8_0`**（勾选） | KV Cache 8-bit 量化，长上下文显存减半且精度无感 |
| **加载** | `physicalBatchSize` | `256` | 平衡 Prefill 吞吐与显存峰值 |
| **加载** | `cpuThreadPoolSize` | `12` | 匹配大核数，避免小核拖慢 |
| **加载** | `speculativeDecoding.draftMtp` / `draftMaxTokens` | `true` / `3` | 开启原生 MTP 投机解码，中位接受率 48.6%，显著提速 |
| **加载** | `numParallelSessions` / `lazyMode` | `1` / `on` | 单路并发省显存 |

---

## 六、给未来使用者：不同电脑配置的模型选择梯度与调参建议

> [!IMPORTANT]
> **上下文长度与防 `compact` 黄金准则**
> - **建议不低于 `64k (65536)`，在硬件与模型其他参数（KV `q8_0` 量化、MoE 卸载比例）允许时能高则高**：`64k` 基本无压缩，`128k (131072)` 已基本完全不压缩。
> - **为什么要防 `compact`？** 一旦触发上下文压缩，不仅会丢失前文细节，更会在 90 分钟考场里白白浪费大量重新总结、重读文件与重算 KV Cache 的时间。
> - **与工作流的配合**：正因如此，本工作站才设计了 **「`PLAN` 会话直接一次性输入完整全部题目 → 落盘 `ARCH.md` → `DO` 按任务分空白会话逐个完成」** 的流程，从根源把单会话上下文压到最低。

| 你的电脑配置 | 推荐模型与量化 | 关键加载 / 推理参数 | 预期体验与建议 |
|---|---|---|---|
| **6 GB VRAM / 集显 + 16 GB RAM**（轻薄本） | `8B–14B` 级别 `Q4_K_M`（如 Qwen 系列 8B/14B） | 优先开 KV `q8_0` 争取 `contextLength = 65536`（内存吃紧时降 `32768～49152`），`budgetTokens = 2048` | 轻快不卡顿；**务必严格执行每做 1 题新开 1 个空白会话**，防触发 `compact` |
| **8 GB VRAM + 16–24 GB RAM**（主流游戏本） | 16 GB RAM 选 `14B Q4_K_M`；24 GB RAM 可试 `35B-A3B Q3_K_M / UD-Q3_K_XL` | `35B-A3B`：`numCpuExpertLayersRatio = 0.88～0.92`，优先 `contextLength = 65536`（配 KV `q8_0`），`budgetTokens = 4096` | 24 GB 内存跑 3-bit MoE 需关闭浏览器等后台大户 |
| **12 GB VRAM + 32 GB RAM**（作者同档） | **`Qwen4-35B-A3B-UD-Q4_K_M`** | 直接套用第五节定案参数（`0.82` / `65536～98304` / `q8_0` / `MTP=3` / `4096`） | 约 `49 tok/s`，加载 `10 s`，`64k～96k` 基本不触发 `compact` |
| **16–24+ GB VRAM + 32–64 GB RAM**（或 Mac 36–64 GB 统一内存） | `Qwen4-35B-A3B` `UD-Q4_K_M` 或 `Q6_K` | 将 `numCpuExpertLayersRatio` 降至 `0.20～0.50`（24GB+ VRAM 或 Mac 可全量驻留），`contextLength = 98304～131072` (`128k`) | `128k` 基本完全不压缩，生成速率与长上下文余量极充裕 |

---

## 七、进阶加速可选方案：使用 Strata 加速 `Qwen4-35B-A3B`

> [!NOTE]
> 本节基于公开社区资料与 [Strata](https://github.com/Niko1221/Strata) 官方文档整理（作者 2027 实考使用的是 LM Studio Bionic），**仅供具备折腾能力且赛前时间充裕的进阶玩家参考**。切忌在考前临时更换推理引擎，务必提前在断网环境下实测稳定后再带入考场。

### 1. 为什么 Strata 对 `Qwen4-35B-A3B` 有加速潜力？
`Qwen4-35B-A3B` 虽然每次仅激活约 3B 参数，但完整权重中还包含约 **20B 稀疏 Engram 表**与 **2B 原生 MTP 投机头**。当显存小于完整权重时，常规卸载容易受限于内存带宽；而 **Strata** 针对 MoE 架构做了专项优化：
- **三级分层与动态热点缓存（`--expert-cache auto`）**：将高频热点专家常驻显存，冷门专家与 Engram 表留在系统内存或 NVMe SSD 按需流式调度；
- **原生 MTP 投机解码 + 专用几何路径**：直接利用 `Qwen4` 内置 `nextn_predict_layers` 提升 Decode 吞吐；
- **实际效果参考**：公开社区在显存受限的 MoE Offload 场景下实测，Strata 的 Decode 速率相比基线 `llama.cpp` 卸载路径可提升约 **50%～60%+**（但长上下文 Prefill 仍受 PCIe 与内存带宽制约）。

### 2. 谁适合用 Strata vs 谁继续用 Bionic 更稳？

| 人群分类 | 建议方案 | 理由与前提条件 |
|---|---|---|
| **进阶玩家（8GB～16GB 显存 + ≥32GB 内存 + NVMe SSD）** | **可尝试 Strata** | 希望把 `Qwen4-35B-A3B` 的 Decode 速率进一步榨干，或 8GB 显存想越级跑 35B MoE；可通过其 OpenAI 兼容接口（`/v1/chat/completions`）对接各类 Coding Agent |
| **求稳 / 临近开考 / 图形界面党** | **继续用 LM Studio Bionic** | 开箱即用、零编译折腾；作者本机 Bionic 约 `49 tok/s` 已完全满足 90 分钟考场需求 |
| **轻薄本（≤16GB 内存或非 NVMe SSD）** | **不建议硬上 35B MoE** | 即使使用 Strata 仍会因内存/盘抖动掉速，建议直接选用 8B～14B `Q4_K_M` 模型 |
