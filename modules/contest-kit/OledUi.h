#ifndef __OLED_UI_H
#define __OLED_UI_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
/**
  * 函    数：在任意区域 (x, y, w) 绘制 8x16 左右分栏条 (适配 Y=8/24/40 与右侧滚动条)
  */
void OledUi_DrawSplitBar(uint8_t x, uint8_t y, uint8_t w, uint8_t invert, const char *left_str, const char *right_str);

/**
  * 函    数：在右侧 (x, y, h) 绘制 3px 宽垂直滚动条 (含虚线轨道与比例滑块)
  */
void OledUi_DrawScrollBar(uint8_t x, uint8_t y, uint8_t h, uint8_t top, uint8_t visible, uint8_t total);

/**
  * 函    数：绘制圆弧 (0度=右, 90度=上, 180度=左; dashed!=0 为虚线，适合雷达扇区)
  */
void OledUi_DrawArc(int16_t cx, int16_t cy, uint8_t r, int16_t start_deg, int16_t end_deg, uint8_t dashed);

/**
  * 函    数：在现有波形框内叠加绘制第二条波形 (无边框坐标轴，dashed!=0 为虚线，适合历史对比)
  */
void OledUi_DrawWaveOverlay(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
                            const uint16_t *samples, uint8_t count, uint16_t y_max, uint8_t dashed);

#endif

typedef enum {
    OLED_SYM_DEGREE, /* ° */
    OLED_SYM_PLUS_MINUS, /* ± */
    OLED_SYM_OHM, /* Ω */
    OLED_SYM_MICRO, /* μ */
    OLED_SYM_MUL, /* × */
    OLED_SYM_DIV, /* ÷ */
    OLED_SYM_LE, /* ≤ */
    OLED_SYM_GE, /* ≥ */
    OLED_SYM_NE, /* ≠ */
    OLED_SYM_APPROX, /* ≈ */
    OLED_SYM_UP, /* ↑ */
    OLED_SYM_DOWN, /* ↓ */
    OLED_SYM_LEFT, /* ← */
    OLED_SYM_RIGHT, /* → */
    OLED_SYM_CHECK, /* ✓ */
    OLED_SYM_CROSS, /* ✗ */
    OLED_SYM_NOTE, /* ♪ */
    OLED_SYM_DOT, /* ● */
    OLED_SYM_CIRCLE, /* ○ */
    OLED_SYM_TRI_UP, /* ▲ */
    OLED_SYM_TRI_DOWN, /* ▼ */
    OLED_SYM_TRI_LEFT, /* ◀ */
    OLED_SYM_TRI_RIGHT, /* ▶ */
    OLED_SYM_COUNT
} OledUiSymbol;

/* @usage 6x8 pixel cell, invert=1 reverses ink and background. */
void OledUi_DrawSymbol6x8(uint8_t x, uint8_t y, uint8_t sym, uint8_t invert);

#define OLED_UI_ALIGN_LEFT   0U
#define OLED_UI_ALIGN_CENTER 1U
#define OLED_UI_ALIGN_RIGHT  2U

/**
  * 函    数：发送 9 个 SCL 时钟脉冲 + STOP，释放可能被复位卡死的 SSD1306 I2C 总线
  */
void OledUi_BusRecover(void);

/**
  * 函    数：总线恢复 + 重发 SSD1306 核心寄存器（不关屏不清显存）并强制补发整帧，用于掉电热拔插自愈
  */
void OledUi_RecoverDisplay(void);

/**
  * 函    数：统一初始化 OLED（总线恢复 -> OLED_Init -> OLED_GFX_Init）
  */
/* @usage 先 Tick_Init 和 Delay_Init；本函数已初始化 SSD1306 与显存。 */
void OledUi_Init(void);

/**
  * 函    数：开始绘制新一帧（若上一帧仍在分页发送中返回 0 防撕裂；空闲则清显存并返回 1）
  */
/* @usage 0 正发送旧帧，应保留重绘标志；1 已清显存，需重画全页及常驻项。 */
uint8_t OledUi_BeginFrame(void);

/**
  * 函    数：提交新一帧，启动非阻塞分页发送（配合主循环 OledUi_Service）
  */
void OledUi_CommitFrame(void);

/**
  * 函    数：主循环每轮调用一次，发送 1 页（128B；无变化脏页自动跳过）
  */
/* @usage 主循环每圈调；每次发送至多一页，帧完才接受下一次 BeginFrame。 */
void OledUi_Service(void);

/**
  * 函    数：查询当前是否仍在分页发送中（1=忙，0=空闲）
  */
uint8_t OledUi_IsBusy(void);

/**
  * 函    数：在显存第 row_0_to_3 行 (0..3) 正常显示 8x16 文本（自动补空格至 16 字符防残影）
  */
/* @usage 16 列 ASCII；第二参是格式串，已有文本请传 "%s", text。 */
void OledUi_DrawRow(uint8_t row_0_to_3, const char *fmt, ...);

/**
  * 函    数：在显存第 row_0_to_3 行 (0..3) 反白高亮显示 8x16 文本（黑字白底，专做菜单选中项/顶栏）
  */
void OledUi_DrawRowInvert(uint8_t row_0_to_3, const char *fmt, ...);

/**
  * 函    数：在显存任意像素坐标 (x, y) 绘制 8x16 字符串（invert=1 反白，可与 16x16 汉字同行混排）
  */
void OledUi_DrawStr(uint8_t x, uint8_t y, const char *str, uint8_t invert);

/**
  * 函    数：在显存 (x, y) 绘制 16x32 双倍放大字符/大号读数（复用 OLED_F8x16，零额外字库开销，invert=1 反白）
  */
void OledUi_DrawBigStr(uint8_t x, uint8_t y, const char *str, uint8_t invert);

/**
  * 函    数：在显存任意坐标绘制 6x8 紧凑字符串（invert=1 反白）
  */
void OledUi_DrawSmallStr(uint8_t x, uint8_t y, const char *str, uint8_t invert);

/**
  * 函    数：在显存第 row_0_to_7 行 (0..7) 显示 6x8 紧凑文本（一屏 8 行 x 21 字符，自动补空格）
  */
/* @usage 21 列 ASCII，row=0..7；波形与常驻项须按像素留区。 */
void OledUi_DrawSmallRow(uint8_t row_0_to_7, const char *fmt, ...);

/**
  * 函    数：在显存第 row_0_to_7 行 (0..7) 反白高亮显示 6x8 紧凑文本
  */
void OledUi_DrawSmallRowInvert(uint8_t row_0_to_7, const char *fmt, ...);

/**
  * 函    数：在显存 (x, y) 绘制单个 16x16 点阵汉字/图标（兼容 TitleFont.h / gen_oled_font.py）
  */
void OledUi_DrawBitmap16x16(uint8_t x, uint8_t y, const uint16_t rows[16]);

/**
  * 函    数：在显存 (x, y) 连续绘制 count 个 16x16 汉字/图标（间距 16px）
  */
void OledUi_DrawGlyphs16x16(uint8_t x, uint8_t y, const uint16_t (*glyphs)[16], uint8_t count);

/**
  * 函    数：在显存 (x, y) 绘制任意尺寸单色位图（每行 (w+7)/8 字节 MSB-first，配合 gen_oled_font.py --image）
  */
void OledUi_DrawBitmap(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *bytes);

/**
  * 函    数：绘制矩形（filled=1 实心，0 空心）
  */
void OledUi_DrawRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t filled);

/**
  * 函    数：局部擦除矩形区域（全部清 0）
  */
void OledUi_ClearRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h);

/**
  * 函    数：纯整数中点画圆（filled=1 实心圆，0 空心圆）
  */
void OledUi_DrawCircle(int16_t cx, int16_t cy, uint8_t r, uint8_t filled);

/**
  * 函    数：在显存绘制矩形进度条（pct 限幅 0..100）
  */
void OledUi_DrawProgressBar(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t pct);

/**
  * 函    数：在下半屏 (X=4..127, Y=32..63) 绘制坐标轴与波形折线
  */
void OledUi_DrawWave(const uint16_t *samples, uint8_t count, uint16_t y_max);

/**
  * 函    数：在任意矩形区域 (x, y, w, h) 绘制坐标轴与波形折线（ref_val>0 且 <=y_max 时画水平参考虚线）
  */
/* @usage 绘区尺寸单位像素；需另画轴标刻度，不会自动输出 3V/0V 标签。 */
void OledUi_DrawWaveEx(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
                       const uint16_t *samples, uint8_t count,
                       uint16_t y_max, uint16_t ref_val);

/**
  * 函    数：设置 SSD1306 硬件对比度/亮度 (0..255)
  */
void OledUi_SetContrast(uint8_t level);

/**
  * 函    数：控制 SSD1306 硬件亮屏 (on!=0) 或息屏省电 (on==0)
  */
void OledUi_SetDisplayOn(uint8_t on);

/**
  * 函    数：控制 SSD1306 硬件全屏反色 (invert!=0) 或正常显示 (invert==0)
  */
void OledUi_SetGlobalInvert(uint8_t invert);

/**
  * 函    数：在显存画单个像素 (color!=0 点亮, 0 熄灭)
  */
void OledUi_DrawPixel(int16_t x, int16_t y, uint8_t color);

/**
  * 函    数：在显存画任意直线 (dotted!=0 为虚线)
  */
void OledUi_DrawLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint8_t dotted);

/**
  * 函    数：在显存画水平线 (起点 x, y, 长度 len, dotted!=0 为虚线)
  */
void OledUi_DrawHLine(uint8_t x, uint8_t y, uint8_t len, uint8_t dotted);

/**
  * 函    数：在显存画垂直线 (起点 x, y, 长度 len, dotted!=0 为虚线)
  */
void OledUi_DrawVLine(uint8_t x, uint8_t y, uint8_t len, uint8_t dotted);

/**
  * 函    数：绘制圆角矩形框 (四角各内缩 1px)
  */
void OledUi_DrawRoundRect(uint8_t x, uint8_t y, uint8_t w, uint8_t h);

/**
  * 函    数：绘制竖向柱条 (pct 限幅 0..100, 自底向上填充)
  */
void OledUi_DrawVBar(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t pct);

/**
  * 函    数：绘制稀疏点阵网格边框 (cols/rows 为分格数)
  */
void OledUi_DrawGrid(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t cols, uint8_t rows);

/**
  * 函    数：在显存 (x, y) 绘制单个 16x16 点阵汉字/图标 (invert!=0 时黑字白底不透明)
  */
void OledUi_DrawBitmap16x16Ex(uint8_t x, uint8_t y, const uint16_t rows[16], uint8_t invert);

/**
  * 函    数：在显存 (x, y) 连续绘制 count 个 16x16 汉字/图标 (invert!=0 时黑字白底不透明)
  */
/* @usage count 不能超出 glyphs 剩余元素数；反白图文先留白底再叠字模。 */
void OledUi_DrawGlyphs16x16Ex(uint8_t x, uint8_t y, const uint16_t (*glyphs)[16], uint8_t count, uint8_t invert);

/**
  * 函    数：在显存 (x, y) 绘制任意尺寸单色位图 (invert!=0 时黑字白底不透明)
  */
void OledUi_DrawBitmapEx(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *bytes, uint8_t invert);

/**
  * 函    数：在显存任意坐标 (x, y) 格式化绘制 8x16 字符串
  */
void OledUi_DrawStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：在显存任意坐标 (x, y) 格式化绘制 6x8 紧凑字符串
  */
void OledUi_DrawSmallStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：在显存任意坐标 (x, y) 格式化绘制 16x32 大号字符串
  */
void OledUi_DrawBigStrFmt(uint8_t x, uint8_t y, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：按对齐方式 (OLED_UI_ALIGN_X) 在指定 y 坐标格式化绘制 8x16 字符串
  */
void OledUi_DrawStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：按对齐方式 (OLED_UI_ALIGN_X) 在指定 y 坐标格式化绘制 6x8 紧凑字符串
  */
void OledUi_DrawSmallStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：按对齐方式 (OLED_UI_ALIGN_X) 在指定 y 坐标格式化绘制 16x32 大号字符串
  */
void OledUi_DrawBigStrAlign(uint8_t y, uint8_t align, uint8_t invert, const char *fmt, ...);

/**
  * 函    数：在 8x16 第 row_0_to_3 行绘制左右分栏文本 (左侧左对齐, 右侧右对齐防截断)
  */
void OledUi_DrawSplitRow(uint8_t row_0_to_3, uint8_t invert, const char *left_str, const char *right_str);

/**
  * 函    数：在 6x8 第 row_0_to_7 行绘制左右分栏紧凑文本 (左侧左对齐, 右侧右对齐)
  */
void OledUi_DrawSplitSmallRow(uint8_t row_0_to_7, uint8_t invert, const char *left_str, const char *right_str);

/**
  * 函    数：计算总像素宽度 total_px 在 128px 屏上的居中起始 X 坐标
  */
uint8_t OledUi_CalcCenterX(uint8_t total_px);

/**
  * 函    数：计算可滚动菜单的窗口起始项索引
  */
uint8_t OledUi_CalcScrollTop(uint8_t selected, uint8_t total, uint8_t visible, uint8_t current_top);

/**
  * 函    数：在任意区域 (x, y, w) 绘制 8x16 左右分栏条 (适配 Y=8/24/40 与右侧滚动条)
  */
void OledUi_DrawSplitBar(uint8_t x, uint8_t y, uint8_t w, uint8_t invert, const char *left_str, const char *right_str);

/**
  * 函    数：在右侧 (x, y, h) 绘制 3px 宽垂直滚动条 (含虚线轨道与比例滑块)
  */
void OledUi_DrawScrollBar(uint8_t x, uint8_t y, uint8_t h, uint8_t top, uint8_t visible, uint8_t total);

/**
  * 函    数：绘制圆弧 (0度=右, 90度=上, 180度=左; dashed!=0 为虚线，适合雷达扇区)
  */
void OledUi_DrawArc(int16_t cx, int16_t cy, uint8_t r, int16_t start_deg, int16_t end_deg, uint8_t dashed);

/**
  * 函    数：在现有波形框内叠加绘制第二条波形 (无边框坐标轴，dashed!=0 为虚线，适合历史对比)
  */
void OledUi_DrawWaveOverlay(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
                            const uint16_t *samples, uint8_t count, uint16_t y_max, uint8_t dashed);

#endif

