# OLED 128×64 页面规划与高分排版蓝图库

## 1. 字号与列宽像素硬表（128×64 单色屏）

| 字号 / API | 单字宽高 | 整行最大字符数 | 行高与 Y 坐标 | 适用场景 |
|---|---|---|---|---|
| `6×8` (`DrawSmallRow` / `DrawSmallStr`) | 6×8 px | **21 字符** (6×21=126px) | 8 行 (`row 0..7`, `Y = r*8`) | 状态底栏、双卡片次要参数、示波器 VPP/M、紧凑表格 |
| `8×16` (`DrawRow` / `DrawStr`) | 8×16 px | **16 字符** (8×16=128px) | 4 行 (`row 0..3`, `Y = r*16`) | 顶栏、常规菜单项、中英混排英文部分 |
| `16×32` (`DrawBigStr` / `DrawBigStrAlign`) | 16×32 px | **8 字符** (16×8=128px) | 占 32px 高（建议 `Y=14..45`） | 仪表盘核心读数（电压、温度、距离、倒计时） |
| `16×16` 中文 (`DrawGlyphs16x16` / `Ex`) | 16×16 px | **8 汉字** (16×8=128px) | 16px 高（同行英文 Y 对齐） | 校赛标题、状态中文标签；**反白条上必须用 `Ex(..., 1U)`** |
| `12/24/32` 自定义中文 (`gen_oled_font.py --size`) | N×N px | `128 / N` 字 | N px 高 | 24×24/32×32 大标题（`DrawBitmapEx`） |

## 2. 常用防截断与反白顶栏三步公式（8×16 严禁超 16 字符）

- 波形名称：`WAVE_SINE` → `SIN`，`WAVE_SQUARE` → `SQR`，`WAVE_TRIANGLE` → `TRI`，`WAVE_UNKNOWN` → `WAIT` / `UNK`
- 状态词：`RUNNING` → `RUN`，`STOPPED` → `STOP`，`OVERFLOW` → `OVF`，`PAUSED` → `PAUSE`，`NORMAL` → `OK`，`ALARM` → `ALM`
- **全宽分栏**：`OledUi_DrawSplitRow(row, invert, left, right)`（仅限 `Y=0/16/32/48` 全宽）；**非整行或带滚动条菜单**必须用 `OledUi_DrawSplitBar(0U, y, 123U, invert, left, right)` + `OledUi_DrawScrollBar(...)`。
- **反白中英混排顶栏三步公式**（防右侧留黑块与中文隐身）：
  1. `OledUi_DrawRect(0U, 0U, 128U, 16U, 1U);`（先铺通栏白底）
  2. `OledUi_DrawGlyphs16x16Ex(0U, 0U, CustomGlyphs, 2U, 1U);`（黑字白底不透明汉字）
  3. `OledUi_DrawStr(72U, 0U, "T1  PA4", 1U);`（右侧反白英文）

## 3. 定死题 vs 开放题决策流程（会话 1 必做，禁手画 64 列折行 ASCII）

1. **会话 1 禁止手画宽 ASCII 字符画**：直接编写 `oled_layout.json` 并运行：
   ```powershell
   py -X utf8 ..\..\tools\oled_preview.py oled_layout.json --sheet oled_preview.png --scale 3 --strict
   ```
   确保 `errors=0 warnings=0` 后把 `oled_preview.png` 交给用户看图签字（同时附逐行最坏字符数核算表）。
   最小 `oled_layout.json` 示例（参考 `..\..\examples\oled_blueprints.json`）：
   ```json
   {
     "pages": [
       {
         "name": "T1_MAIN",
         "items": [
           {"type": "rect", "x": 0, "y": 0, "w": 128, "h": 16, "filled": 1},
           {"type": "zh16", "x": 0, "y": 0, "text": "电赛", "invert": 1},
           {"type": "str", "x": 72, "y": 0, "text": "T1  PA4", "invert": 1}
         ]
       }
     ]
   }
   ```
2. **定死题（题面明确给出每行格式/坐标）**：
   - 逐行按最坏情况核算字符数（如 `-%02u- %s %uHz` 代入最长枚举值与最大位数），确认 `8×16 ≤ 16`、`6×8 ≤ 21`、`16×32 ≤ 8`。
   - 若题面字面要求会超 16 字符，**禁止偷偷截断**，必须在歧义清单中提出（改缩写或降 `6×8`）。
3. **开放题（题面只说“合理显示 XXX 参数”）**：
   - 直接从下方 **8 套高分蓝图** 选型：反白顶栏 + 核心大字/卡片 + 图形（进度条/柱条/波形/网格）+ `6×8` 底部提示，避免全屏 4 行纯 `DrawRow` 堆砌。

---

## 4. 八套 128×64 高分蓝图

### L1_TITLE_MIX：中英混排主屏
- Y:0..15：`DrawSplitRow(0, 1, "-70-", "RUN")`
- Y:18..33：`DrawStr(12, 18, "2026NJUPT", 0)` + `DrawGlyphs16x16(84, 18, CustomGlyphs, 2)`
- Y:38：`DrawHLine(4, 38, 120, 0)`
- Y:42..57：`DrawSplitRow(3, 0, "HB:1.0s", "KEY:PA7")`

### L2_DASH_BIG：单核心大字仪表盘
- Y:0..7：`DrawSplitSmallRow(0, 1, "VOLTMETER", "PA4")`
- Y:12..43：`DrawBigStrAlign(12, OLED_UI_ALIGN_CENTER, 0, "3.28V")`
- Y:47..53：`DrawProgressBar(8, 47, 112, 7, pct)`
- Y:56..63：`DrawSplitSmallRow(7, 0, "MIN:0.00V", "MAX:3.30V")`

### L3_DUAL_CARD：双参数圆角双卡片（适配温湿度/双路采集）
- Y:0..7：`DrawSplitSmallRow(0, 1, "DHT11 MONITOR", "OK")`
- Y:11..52：左卡 `DrawRoundRect(2, 11, 60, 42)` + `DrawSmallStr(8, 15, "TEMP", 0)` + `DrawStrFmt(8, 28, 0, "25.6C")`；右卡 `DrawRoundRect(66, 11, 60, 42)` + `DrawSmallStr(72, 15, "HUMI", 0)` + `DrawStrFmt(72, 28, 0, "58.0%")`
- Y:56..63：`DrawSplitSmallRow(7, 0, "TH:30.0C", "PB15")`

### L4_QUAD_GRID：2×2 四宫格参数面板
- Y:0..7：`DrawSmallRowInvert(0, "SYSTEM MONITOR")`
- Y:10..53：`DrawGrid(2, 10, 124, 44, 2, 2)`；4 格分别用 `DrawSmallStrFmt` 填 `FREQ`/`DUTY`/`VPP`/`AVG`
- Y:56..63：`DrawSplitSmallRow(7, 0, "MODE:AUTO", "T1")`

### L5_SCROLL_MENU：可滚动反白参数菜单（直接抄 C89 骨架）
- `Y:0..7`：`OledUi_DrawSplitSmallRow(0U, 1U, "SETTINGS", "2/5");`
- `Y:8, 24, 40`（3 行可见，`w=123` 避开滚动条）：
  ```c
  top = OledUi_CalcScrollTop(sel, total, 3U, top);
  for (i = 0U; i < 3U; i++) {
      idx = (uint8_t)(top + i);
      OledUi_DrawSplitBar(0U, (uint8_t)(8U + i * 16U), 123U, (idx == sel) ? 1U : 0U, labels[idx], vals[idx]);
  }
  OledUi_DrawScrollBar(125U, 8U, 48U, top, 3U, total);
  ```
- `Y:56..63`：`OledUi_DrawSplitSmallRow(7U, 0U, "PA7:EDIT", "ENC:MOVE");`

### L6_SCOPE_COMPACT：紧凑示波器（零超宽截断）
- Y:0..15：`DrawSplitRow(0, 1, "-70-", "SIN 100Hz")`（或 `"TRI 200Hz"` / `"WAIT"`）
- Y:16..23：`DrawSmallRow(2, "VPP:2.98V M:1.50V")`
- Y:26..63：`DrawGrid(4, 26, 124, 38, 4, 2)` + `DrawWaveEx(4, 26, 124, 38, trace, N, 4095, 2048)`

### L7_VBAR_CHART：多通道竖向柱状图 / 7 音阶柱条
- Y:0..7：`DrawSplitSmallRow(0, 1, "SPECTRUM / YP", "STEP:3")`
- Y:12..51：7 根 `DrawVBar(6 + i*17, 12, 12, 40, pct[i])`
- Y:56..63：`DrawSmallStr` 标注 `1  2  3  4  5  6  7`

### L8_ALARM_STATUS：阈值报警 / 分档状态屏
- Y:0..15：`DrawSplitRow(0, 1, "DIST ALARM", "RUN")`
- Y:18..33：`DrawCircle(12, 26, 5, is_alarm)` + `DrawStrFmt(24, 18, 0, "D:%3u.%ucm", cm, dec)`
- Y:37..44：`DrawProgressBar(4, 37, 120, 8, pct)`
- Y:56..63：`DrawSplitSmallRow(7, 0, "TH:20.0cm", "ALM:BUZZ")`
