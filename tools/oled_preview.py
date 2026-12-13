import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WS_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from c_source import active_c, int_literal, iter_calls, object_macros, resolve_token
from file_io import atomic_output, decode_text, generated_file_lock, write_text_atomic
from gen_oled_font import format_glyph_block, load_font, render_char_16x16, render_char_nxn  # noqa: E402
from gen_oled_icon import ICONS as PRESET_ICONS, render_icon  # noqa: E402

OLED_FONT_H = WS_ROOT / "templates" / "f103c8-spl" / "Hardware" / "OLED_Font.h"
OLED_UI_C = WS_ROOT / "modules" / "contest-kit" / "OledUi.c"

_F8X16_CACHE: list[list[int]] | None = None
_F5X7_CACHE: list[list[int]] | None = None


def load_f8x16() -> list[list[int]]:
    global _F8X16_CACHE
    if _F8X16_CACHE is not None:
        return _F8X16_CACHE
    txt = OLED_FONT_H.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"OLED_F8x16\s*\[\s*\]\s*\[\s*16\s*\]\s*=\s*\{(.*?)\};", txt, re.S)
    if not m:
        raise RuntimeError(f"无法解析 {OLED_FONT_H}")
    body = re.sub(r"//.*", "", m.group(1))
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    nums = [int(x, 16) for x in re.findall(r"0x[0-9A-Fa-f]+", body)]
    glyphs = [nums[i : i + 16] for i in range(0, len(nums), 16) if len(nums[i : i + 16]) == 16]
    while len(glyphs) < 95:
        glyphs.append([0] * 16)
    _F8X16_CACHE = glyphs[:95]
    return _F8X16_CACHE


def load_f5x7() -> list[list[int]]:
    global _F5X7_CACHE
    if _F5X7_CACHE is not None:
        return _F5X7_CACHE
    txt = OLED_UI_C.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"font5x7\s*\[\s*95\s*\]\s*\[\s*5\s*\]\s*=\s*\{(.*?)\};", txt, re.S)
    if not m:
        raise RuntimeError(f"无法解析 {OLED_UI_C}")
    nums = [int(x, 16) for x in re.findall(r"0x[0-9A-Fa-f]+", m.group(1))]
    glyphs = [nums[i : i + 5] for i in range(0, len(nums), 5) if len(nums[i : i + 5]) == 5]
    while len(glyphs) < 95:
        glyphs.append([0] * 5)
    _F5X7_CACHE = glyphs[:95]
    return _F5X7_CACHE


class OledSim:
    def __init__(self) -> None:
        self.vbuf = [[0] * 128 for _ in range(64)]
        self.footprint: set[tuple[int, int]] | None = None
        self.f8x16 = load_f8x16()
        self.f5x7 = load_f5x7()
        self._zh_fonts: dict[int, ImageFont.FreeTypeFont] = {}

    def clear(self) -> None:
        for y in range(64):
            for x in range(128):
                self.vbuf[y][x] = 0

    def set_pixel(self, x: int, y: int, c: int) -> None:
        if self.footprint is not None:
            self.footprint.add((x, y))
        if 0 <= x < 128 and 0 <= y < 64:
            self.vbuf[y][x] = 1 if c else 0

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, dotted: int = 0) -> None:
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        step = 0
        while True:
            if not dotted or (step % 2 == 0):
                self.set_pixel(x0, y0, 1)
            if x0 == x1 and y0 == y1:
                break
            e2 = err * 2
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy
            step += 1

    def draw_rect(self, x: int, y: int, w: int, h: int, filled: int = 0) -> None:
        if w <= 0 or h <= 0:
            return
        if filled:
            for ix in range(w):
                for iy in range(h):
                    self.set_pixel(x + ix, y + iy, 1)
        else:
            self.draw_line(x, y, x + w - 1, y, 0)
            self.draw_line(x, y + h - 1, x + w - 1, y + h - 1, 0)
            self.draw_line(x, y, x, y + h - 1, 0)
            self.draw_line(x + w - 1, y, x + w - 1, y + h - 1, 0)

    def clear_rect(self, x: int, y: int, w: int, h: int) -> None:
        for ix in range(w):
            for iy in range(h):
                self.set_pixel(x + ix, y + iy, 0)

    def draw_round_rect(self, x: int, y: int, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        if w < 4 or h < 4:
            self.draw_rect(x, y, w, h, 0)
            return
        x1, y1 = x + w - 1, y + h - 1
        self.draw_line(x + 1, y, x1 - 1, y, 0)
        self.draw_line(x + 1, y1, x1 - 1, y1, 0)
        self.draw_line(x, y + 1, x, y1 - 1, 0)
        self.draw_line(x1, y + 1, x1, y1 - 1, 0)

    def draw_circle(self, cx: int, cy: int, r: int, filled: int = 0) -> None:
        if r == 0:
            self.set_pixel(cx, cy, 1)
            return
        x, y, err = r, 0, 1 - r
        while x >= y:
            if filled:
                for px in range(cx - x, cx + x + 1):
                    self.set_pixel(px, cy + y, 1)
                    self.set_pixel(px, cy - y, 1)
                for px in range(cx - y, cx + y + 1):
                    self.set_pixel(px, cy + x, 1)
                    self.set_pixel(px, cy - x, 1)
            else:
                for px, py in [
                    (cx + x, cy + y), (cx - x, cy + y), (cx + x, cy - y), (cx - x, cy - y),
                    (cx + y, cy + x), (cx - y, cy + x), (cx + y, cy - x), (cx - y, cy - x),
                ]:
                    self.set_pixel(px, py, 1)
            y += 1
            if err < 0:
                err += 2 * y + 1
            else:
                x -= 1
                err += 2 * (y - x) + 1

    def draw_arc(self, cx: int, cy: int, r: int, start_deg: int, end_deg: int, dotted: int = 0) -> None:
        """绘制圆弧 (0度=右, 90度=上, 180度=左)，1:1 复刻 OledUi_DrawArc。"""
        if r <= 0:
            self.set_pixel(cx, cy, 1)
            return
        if start_deg > end_deg:
            start_deg, end_deg = end_deg, start_deg
        prev_x, prev_y = 0, 0
        first = True
        for deg in range(start_deg, end_deg + 1, 5):
            rad = math.radians(deg)
            px = cx + int(round(r * math.cos(rad)))
            py = cy - int(round(r * math.sin(rad)))
            if not first:
                self.draw_line(prev_x, prev_y, px, py, dotted)
            prev_x, prev_y = px, py
            first = False

    def draw_icon(self, x: int, y: int, icon_name: str, size: int = 32) -> None:
        """渲染内置单色矢量图标到显存。"""
        img = render_icon(icon_name, size)
        px = img.load()
        for iy in range(size):
            for ix in range(size):
                if px[ix, iy]:
                    self.set_pixel(x + ix, y + iy, 1)

    def draw_char8x16(self, x: int, y: int, ch: str, invert: int = 0) -> None:
        idx = ord(ch) - 32 if 32 <= ord(ch) <= 126 else 0
        fg, bg = (0, 1) if invert else (1, 0)
        g = self.f8x16[idx]
        for col in range(8):
            top_b, bot_b = g[col], g[col + 8]
            for bit in range(8):
                self.set_pixel(x + col, y + bit, fg if (top_b & (1 << bit)) else bg)
                self.set_pixel(x + col, y + 8 + bit, fg if (bot_b & (1 << bit)) else bg)

    def draw_str(self, x: int, y: int, s: str, invert: int = 0) -> None:
        cx = x
        for ch in s:
            if cx >= 128:
                break
            self.draw_char8x16(cx, y, ch, invert)
            cx += 8

    def draw_big_str(self, x: int, y: int, s: str, invert: int = 0) -> None:
        cx = x
        fg, bg = (0, 1) if invert else (1, 0)
        for ch in s:
            if cx >= 128:
                break
            idx = ord(ch) - 32 if 32 <= ord(ch) <= 126 else 0
            g = self.f8x16[idx]
            for col in range(8):
                top_b, bot_b = g[col], g[col + 8]
                px = cx + col * 2
                for bit in range(8):
                    ct = fg if (top_b & (1 << bit)) else bg
                    cb = fg if (bot_b & (1 << bit)) else bg
                    pyt, pyb = y + bit * 2, y + 16 + bit * 2
                    for dx in (0, 1):
                        for dy in (0, 1):
                            self.set_pixel(px + dx, pyt + dy, ct)
                            self.set_pixel(px + dx, pyb + dy, cb)
            cx += 16

    def draw_small_str(self, x: int, y: int, s: str, invert: int = 0) -> None:
        cx = x
        fg, bg = (0, 1) if invert else (1, 0)
        for ch in s:
            if cx > 122:
                break
            idx = ord(ch) - 32 if 32 <= ord(ch) <= 126 else 0
            g = self.f5x7[idx]
            for col in range(5):
                bits = g[col]
                for row in range(8):
                    on = row < 7 and bool(bits & (1 << row))
                    self.set_pixel(cx + col, y + row, fg if on else bg)
            for row in range(8):
                self.set_pixel(cx + 5, y + row, bg)
            cx += 6

    def draw_zh(self, x: int, y: int, text: str, size: int = 16, invert: int = 0, opaque: int = 0) -> None:
        if size not in self._zh_fonts:
            font_px = 15 if size == 16 else max(8, size - 1)
            self._zh_fonts[size] = load_font(font_px, "auto")
        font = self._zh_fonts[size]
        fg, bg = (0, 1) if invert else (1, 0)
        for idx, ch in enumerate(text):
            px = x + idx * size
            if px >= 128:
                break
            if size == 16:
                rows = render_char_16x16(ch, font)
                for r in range(16):
                    for c in range(16):
                        on = bool(rows[r] & (0x8000 >> c))
                        if opaque or invert:
                            self.set_pixel(px + c, y + r, fg if on else bg)
                        elif on:
                            self.set_pixel(px + c, y + r, 1)
            else:
                data = render_char_nxn(ch, font, size)
                rb = (size + 7) // 8
                for r in range(size):
                    for c in range(size):
                        on = bool(data[r * rb + (c >> 3)] & (0x80 >> (c & 7)))
                        if opaque or invert:
                            self.set_pixel(px + c, y + r, fg if on else bg)
                        elif on:
                            self.set_pixel(px + c, y + r, 1)

    def draw_progress(self, x: int, y: int, w: int, h: int, pct: int) -> None:
        if w < 4 or h < 4:
            return
        pct = max(0, min(100, pct))
        self.draw_rect(x, y, w, h, 0)
        fw = ((w - 2) * pct + 50) // 100
        if fw > 0:
            self.draw_rect(x + 1, y + 1, fw, h - 2, 1)

    def draw_vbar(self, x: int, y: int, w: int, h: int, pct: int) -> None:
        if w < 4 or h < 4:
            return
        pct = max(0, min(100, pct))
        self.draw_rect(x, y, w, h, 0)
        self.clear_rect(x + 1, y + 1, w - 2, h - 2)
        fh = ((h - 2) * pct + 50) // 100
        if fh > 0:
            self.draw_rect(x + 1, y + h - 1 - fh, w - 2, fh, 1)

    def draw_grid(self, x: int, y: int, w: int, h: int, cols: int, rows: int) -> None:
        if w < 4 or h < 4:
            return
        self.draw_rect(x, y, w, h, 0)
        if cols > 1:
            for i in range(1, cols):
                pos = x + i * (w - 1) // cols
                for p in range(y + 2, y + h - 1, 3):
                    self.set_pixel(pos, p, 1)
        if rows > 1:
            for i in range(1, rows):
                pos = y + i * (h - 1) // rows
                for p in range(x + 2, x + w - 1, 4):
                    self.set_pixel(p, pos, 1)

    def draw_wave_ex(self, x: int, y: int, w: int, h: int, samples: list[int], y_max: int, ref_val: int = 0) -> None:
        if len(samples) < 2 or y_max <= 0 or w < 4 or h < 4:
            return
        xr, yb, ypb = x + w - 1, y + h - 1, y + h - 2
        pw, ph = w - 1, h - 2
        self.draw_line(x, y, x, yb, 0)
        self.draw_line(x, yb, xr, yb, 0)
        if 0 < ref_val <= y_max:
            ry = ypb - (ref_val * ph + y_max // 2) // y_max
            self.draw_line(x + 1, ry, xr, ry, 1)
        px_prev, py_prev = x, ypb
        cnt = len(samples)
        for i, v in enumerate(samples):
            v = min(y_max, max(0, v))
            px = x + i * pw // (cnt - 1)
            py = ypb - (v * ph + y_max // 2) // y_max
            if i > 0:
                self.draw_line(px_prev, py_prev, px, py, 0)
            px_prev, py_prev = px, py

    def to_image(self, scale: int = 4, grid: bool = False) -> Image.Image:
        img = Image.new("RGB", (128 * scale, 64 * scale), (8, 12, 16))
        draw = ImageDraw.Draw(img)
        for y in range(64):
            for x in range(128):
                if self.vbuf[y][x]:
                    x0, y0 = x * scale, y * scale
                    draw.rectangle([x0, y0, x0 + scale - 1, y0 + scale - 1], fill=(244, 248, 255))
        if grid and scale >= 3:
            for x in range(0, 128 * scale, 8 * scale):
                draw.line([(x, 0), (x, 64 * scale - 1)], fill=(24, 34, 46))
            for y in range(0, 64 * scale, 8 * scale):
                draw.line([(0, y), (128 * scale - 1, y)], fill=(24, 34, 46))
        return img


def _split_pad(left: str, right: str, cols: int) -> str:
    buf = [" "] * cols
    for i, ch in enumerate(left[:cols]):
        buf[i] = ch
    if len(right) >= cols:
        return right[:cols]
    if right:
        start = cols - len(right)
        for i, ch in enumerate(right):
            buf[start + i] = ch
    return "".join(buf)


def _sample_wave(kind: str, n: int = 64, y_max: int = 4095) -> list[int]:
    out = []
    for i in range(n):
        phase = (i * 2.0) / n
        frac = phase - math.floor(phase)
        if kind == "square":
            v = 0.85 if frac < 0.5 else 0.15
        elif kind == "triangle":
            v = 0.15 + 0.7 * (frac * 2.0 if frac < 0.5 else (1.0 - frac) * 2.0)
        elif kind in ("saw", "saw_up", "saw_down"):
            v = 0.15 + 0.7 * ((1 - frac) if kind == "saw_down" else frac)
        else:
            v = 0.5 + 0.38 * math.sin(2.0 * math.pi * phase)
        out.append(int(round(v * y_max)))
    return out


def _align_x(text_len: int, char_w: int, align: str) -> int:
    tw = text_len * char_w
    if tw >= 128 or align == "left":
        return 0
    if align == "center":
        return (128 - tw) // 2
    if align == "right":
        return 128 - tw
    return 0


_JSON_NUMBERS = frozenset("""
    x y w h x0 y0 x1 y1 cx cy r len row invert opaque size start_deg end_deg a1 a2
    dotted dashed filled pct top visible total cols rows y_max ref_val
""".split())
_JSON_TEXT = frozenset("type text left right align icon wave_kind".split())
_WAVE_KINDS = {"sine", "square", "triangle", "saw", "saw_up", "saw_down"}


def _layout_item_issue(item: object) -> str | None:
    if not isinstance(item, dict):
        return "图元须为 JSON 对象"
    kind = item.get("type")
    if kind in ("split_row", "split_small_row", "split_bar") and "left" not in item and "right" not in item:
        return "缺少 'left'/'right' 字段（禁止缩写为 l/r）"
    for key in sorted(_JSON_NUMBERS & item.keys()):
        value = item[key]
        if type(value) is not int or not -32768 <= value <= 32767:
            return f"{key} 须为 [-32768,32767] 的整数"
    for key in sorted(_JSON_TEXT & item.keys()):
        if not isinstance(item[key], str):
            return f"{key} 须为字符串"
    if "align" in item and item["align"] not in ("left", "center", "right"):
        return "align 只接受 left/center/right"
    if kind == "zh" and item.get("size", 16) not in (12, 16, 24, 32):
        return "中文 size 须为 12、16、24 或 32"
    if kind == "arc":
        r = item.get("r", 1)
        start = item.get("start_deg", item.get("a1", 0))
        end = item.get("end_deg", item.get("a2", 180))
        if not 1 <= r <= 255 or not -360 <= start <= 360 or not -360 <= end <= 360:
            return "arc 半径须为 1..255，角度须在 -360..360 度"
    if kind in ("rect", "round_rect", "clear_rect", "progress", "vbar", "grid", "wave"):
        x, y = item.get("x", 0), item.get("y", 0)
        w, h = item.get("w", 1), item.get("h", 1)
        if not (0 <= x < x + w <= 128 and 0 <= y < y + h <= 64):
            return f"矩形 ({x},{y},{w}x{h}) 越出 128x64 或宽高非正"
    if kind in ("hline", "vline"):
        x, y, length = item.get("x", 0), item.get("y", 0), item.get("len", 1)
        limit = 128 - x if kind == "hline" else 64 - y
        if not (0 <= x < 128 and 0 <= y < 64 and 1 <= length <= limit):
            return f"{kind} 起点/长度超出 128x64"
    if kind == "scroll_bar":
        x, y, h = item.get("x", 125), item.get("y", 8), item.get("h", 48)
        top, visible, total = item.get("top", 0), item.get("visible", 3), item.get("total", 5)
        if not (0 <= x <= 125 and 0 <= y and 6 <= h <= 64 - y):
            return "scroll_bar 超出 128x64，或高度小于 6"
        if not (0 <= top <= 255 and 1 <= visible <= 255 and 0 <= total <= 255):
            return "scroll_bar 的 top/visible/total 超出有效范围"
    if kind in ("progress", "vbar") and not 0 <= item.get("pct", 0) <= 100:
        return "pct 须为 0..100 的整数百分比"
    if kind == "grid" and not (1 <= item.get("cols", 4) <= 127 and 1 <= item.get("rows", 2) <= 63):
        return "grid 的 cols/rows 必须为有效正数"
    if kind == "line" and all(k in item for k in ("x0", "y0", "x1", "y1")):
        if any(not (0 <= item["x" + end] < 128 and 0 <= item["y" + end] < 64) for end in "01"):
            return "line 端点超出 128x64"
    if kind == "circle" and not 1 <= item.get("r", 1) <= 255:
        return "circle 半径须为 1..255"
    if kind == "wave":
        y_max = item.get("y_max", 4095)
        if item.get("w", 2) < 2 or item.get("h", 2) < 2 or y_max <= 0:
            return "wave 的宽高须 >=2，y_max 须 >0"
        if item.get("wave_kind", "sine") not in _WAVE_KINDS:
            return f"未知 wave_kind，支持 {', '.join(sorted(_WAVE_KINDS))}"
        if not 0 <= item.get("ref_val", 0) <= y_max:
            return "ref_val 须在 0..y_max"
        if "samples" in item:
            samples = item["samples"]
            if (not isinstance(samples, list) or not 2 <= len(samples) <= 255
                    or any(type(value) is not int or not 0 <= value <= y_max for value in samples)):
                return "samples 须为 2..255 个 0..y_max 的整数，省略才生成示意波形"
    return None


def render_page(page: dict, scale: int = 4, grid: bool = False) -> tuple[Image.Image, dict]:
    sim = OledSim()
    errors: list[str] = []
    warnings: list[str] = []
    # Text overwrites its cell including padding. Outlines occupy only painted pixels.
    content_boxes: dict[int, tuple[str, int, int, int, int]] = {}
    strokes: dict[int, set[tuple[int, int]]] = {}
    invert_bands: list[tuple[int, int, int, int]] = []

    if not isinstance(page, dict) or not isinstance(page.get("items"), list):
        return sim.to_image(scale, grid), {"name": "page", "errors": ["页面须为含 items 数组的对象"], "warnings": []}
    for idx, it in enumerate(page["items"]):
        issue = _layout_item_issue(it)
        if issue:
            kind = it.get("type", "") if isinstance(it, dict) else ""
            errors.append(f"item[{idx}] {kind}: {issue}")
            continue
        t = it.get("type", "")
        sim.footprint = None
        if t in ("arc", "circle", "rect", "round_rect", "clear_rect", "line", "hline", "vline", "grid"):
            strokes[idx] = set()
            sim.footprint = strokes[idx]
        if t in ("row", "row_invert"):
            r = int(it.get("row", 0))
            txt = str(it.get("text", ""))
            inv = 1 if t == "row_invert" else int(it.get("invert", 0))
            if not (0 <= r <= 3):
                errors.append(f"item[{idx}] {t}: row={r} 越界 (应为 0..3)")
                continue
            if len(txt) > 16:
                errors.append(f"item[{idx}] {t}: '{txt}' 长度 {len(txt)} > 16 列，将被截断")
            if any(ord(c) > 127 for c in txt):
                errors.append(f"item[{idx}] {t}: '{txt}' 含非ASCII中文，请改用 zh16")
            y = r * 16
            sim.draw_str(0, y, txt.ljust(16)[:16], inv)
            content_boxes[idx] = (f"{t}@{r}", 0, y, 128, 16)
            if inv:
                invert_bands.append((0, y, 128, 16))
        elif t == "split_row":
            if "left" not in it and "right" not in it:
                errors.append(f"item[{idx}] split_row: 缺少 'left'/'right' 字段（禁止缩写为 l/r）")
                continue
            r = int(it.get("row", 0))
            left, right = str(it.get("left", "")), str(it.get("right", ""))
            inv = int(it.get("invert", 0))
            if not (0 <= r <= 3):
                errors.append(f"item[{idx}] split_row: row={r} 越界 (0..3)")
                continue
            y = r * 16
            sim.draw_str(0, y, _split_pad(left, right, 16), inv)
            if len(left) + len(right) + (1 if left and right else 0) > 16:
                errors.append(f"item[{idx}] split_row: '{left}'+'{right}' 超 16 列")
            if any(ord(c) > 127 for c in left + right):
                errors.append(f"item[{idx}] split_row: 含非ASCII中文，请改用 zh16")
            content_boxes[idx] = (f"split_row@{r}", 0, y, 128, 16)
            if inv:
                invert_bands.append((0, y, 128, 16))
        elif t == "split_bar":
            if "left" not in it and "right" not in it:
                errors.append(f"item[{idx}] split_bar: 缺少 'left'/'right' 字段（禁止缩写为 l/r）")
                continue
            x, y, w = int(it.get("x", 0)), int(it.get("y", 0)), int(it.get("w", 128))
            inv = int(it.get("invert", 0))
            left, right = str(it.get("left", "")), str(it.get("right", ""))
            if w < 8 or x < 0 or y < 0 or x + w > 128 or y + 16 > 64:
                errors.append(f"item[{idx}] split_bar: ({x},{y},{w}x16) 越界或过窄")
                continue
            if inv:
                sim.draw_rect(x, y, w, 16, 1)
                invert_bands.append((x, y, w, 16))
            else:
                sim.clear_rect(x, y, w, 16)
            cols = min(16, w // 8)
            if len(left) + len(right) + bool(left and right) > cols:
                errors.append(f"item[{idx}] split_bar: '{left}'+'{right}' 超 {cols} 列")
            lx = x + (w - cols * 8) // 2
            sim.draw_str(lx, y, _split_pad(left, right, cols), inv)
            if any(ord(c) > 127 for c in left + right):
                errors.append(f"item[{idx}] split_bar: 含非ASCII中文，请改用 zh16")
            content_boxes[idx] = (f"split_bar@{y}", x, y, w, 16)
        elif t == "scroll_bar":
            x, y, h = int(it.get("x", 125)), int(it.get("y", 8)), int(it.get("h", 48))
            top, vis, tot = int(it.get("top", 0)), int(it.get("visible", 3)), int(it.get("total", 5))
            if h >= 6 and vis > 0 and tot > vis:
                sim.draw_line(x + 1, y, x + 1, y + h - 1, 1)
                th = max(4, min(h, (h * vis) // tot))
                mt = tot - vis
                tp = min(top, mt)
                ty = y + ((h - th) * tp) // mt
                sim.draw_rect(x, ty, 3, th, 1)
            content_boxes[idx] = ("scroll_bar", x, y, 3, h)
        elif t in ("small_row", "small_row_invert"):
            r = int(it.get("row", 0))
            txt = str(it.get("text", ""))
            inv = 1 if t == "small_row_invert" else int(it.get("invert", 0))
            if not (0 <= r <= 7):
                errors.append(f"item[{idx}] {t}: row={r} 越界 (0..7)")
                continue
            if len(txt) > 21:
                errors.append(f"item[{idx}] {t}: '{txt}' 长度 {len(txt)} > 21 列，将被截断")
            if any(ord(c) > 127 for c in txt):
                errors.append(f"item[{idx}] {t}: '{txt}' 含非ASCII中文，请改用 zh16")
            y = r * 8
            sim.draw_small_str(0, y, txt.ljust(21)[:21], inv)
            if inv:
                sim.draw_rect(126, y, 2, 8, 1)
            content_boxes[idx] = (f"{t}@{r}", 0, y, 128 if inv else 126, 8)
            if inv:
                invert_bands.append((0, y, 128, 8))
        elif t == "split_small_row":
            if "left" not in it and "right" not in it:
                errors.append(f"item[{idx}] split_small_row: 缺少 'left'/'right' 字段（禁止缩写为 l/r）")
                continue
            r = int(it.get("row", 0))
            left, right = str(it.get("left", "")), str(it.get("right", ""))
            inv = int(it.get("invert", 0))
            if not (0 <= r <= 7):
                errors.append(f"item[{idx}] split_small_row: row={r} 越界 (0..7)")
                continue
            y = r * 8
            sim.draw_small_str(0, y, _split_pad(left, right, 21), inv)
            if len(left) + len(right) + (1 if left and right else 0) > 21:
                errors.append(f"item[{idx}] split_small_row: '{left}'+'{right}' 超 21 列")
            if any(ord(c) > 127 for c in left + right):
                errors.append(f"item[{idx}] split_small_row: 含非ASCII中文，请改用 zh16")
            if inv:
                sim.draw_rect(126, y, 2, 8, 1)
                invert_bands.append((0, y, 128, 8))
            content_boxes[idx] = (f"split_small_row@{r}", 0, y, 128, 8)
        elif t in ("str", "str_align"):
            txt = str(it.get("text", ""))
            y = int(it.get("y", 0))
            inv = int(it.get("invert", 0))
            x = _align_x(len(txt), 8, str(it.get("align", "left"))) if t == "str_align" else int(it.get("x", 0))
            if x < 0 or y < 0 or x + len(txt) * 8 > 128 or y + 16 > 64:
                errors.append(f"item[{idx}] {t}: '{txt}' at ({x},{y}) 超出 128x64")
            if any(ord(c) > 127 for c in txt):
                errors.append(f"item[{idx}] {t}: '{txt}' 含非ASCII中文，请改用 zh16")
            sim.draw_str(x, y, txt, inv)
            content_boxes[idx] = (t, x, y, len(txt) * 8, 16)
        elif t in ("small_str", "small_str_align"):
            txt = str(it.get("text", ""))
            y = int(it.get("y", 0))
            inv = int(it.get("invert", 0))
            x = _align_x(len(txt), 6, str(it.get("align", "left"))) if t == "small_str_align" else int(it.get("x", 0))
            if x < 0 or y < 0 or x + len(txt) * 6 > 128 or y + 8 > 64:
                errors.append(f"item[{idx}] {t}: '{txt}' at ({x},{y}) 超出 128x64")
            if any(ord(c) > 127 for c in txt):
                errors.append(f"item[{idx}] {t}: '{txt}' 含非ASCII中文，请改用 zh16")
            sim.draw_small_str(x, y, txt, inv)
            content_boxes[idx] = (t, x, y, len(txt) * 6, 8)
        elif t in ("big_str", "big_str_align"):
            txt = str(it.get("text", ""))
            y = int(it.get("y", 0))
            inv = int(it.get("invert", 0))
            x = _align_x(len(txt), 16, str(it.get("align", "left"))) if t == "big_str_align" else int(it.get("x", 0))
            if x < 0 or y < 0 or x + len(txt) * 16 > 128 or y + 32 > 64:
                errors.append(f"item[{idx}] {t}: '{txt}' at ({x},{y}) 超出 128x64")
            if any(ord(c) > 127 for c in txt):
                errors.append(f"item[{idx}] {t}: '{txt}' 含非ASCII中文，请改用 zh16")
            sim.draw_big_str(x, y, txt, inv)
            content_boxes[idx] = (t, x, y, len(txt) * 16, 32)
        elif t in ("zh16", "zh"):
            txt = str(it.get("text", ""))
            sz = 16 if t == "zh16" else int(it.get("size", 16))
            x, y = int(it.get("x", 0)), int(it.get("y", 0))
            inv = int(it.get("invert", 0))
            opaque = int(it.get("opaque", 0))
            if x < 0 or y < 0 or x + len(txt) * sz > 128 or y + sz > 64:
                errors.append(f"item[{idx}] {t}: '{txt}' ({len(txt)}x{sz}) at ({x},{y}) 超出 128x64")
            if not inv and not opaque:
                for bx, by, bw, bh in invert_bands:
                    if x < bx + bw and x + len(txt) * sz > bx and y < by + bh and y + sz > by:
                        warnings.append(f"item[{idx}] {t}: 透明汉字 '{txt}' 叠在反白条上会隐身，请改用 invert=1")
            sim.draw_zh(x, y, txt, sz, inv, opaque)
            content_boxes[idx] = (f"{t}({txt})", x, y, len(txt) * sz, sz)
        elif t == "arc":
            cx = it.get("cx", it.get("x"))
            cy = it.get("cy", it.get("y"))
            r_val = it.get("r")
            if cx is None or cy is None or r_val is None:
                errors.append(f"item[{idx}] arc: 缺少必填字段 cx/cy/r")
                continue
            a1 = int(it.get("start_deg", it.get("a1", 0)))
            a2 = int(it.get("end_deg", it.get("a2", 180)))
            dot = int(it.get("dotted", it.get("dashed", 0)))
            sim.draw_arc(int(cx), int(cy), int(r_val), a1, a2, dot)
        elif t in ("icon", "bitmap"):
            x, y = int(it.get("x", 0)), int(it.get("y", 0))
            if "icon" in it:
                icon_name = str(it["icon"])
                sz = int(it.get("size", 32))
                if icon_name not in PRESET_ICONS:
                    errors.append(f"item[{idx}] {t}: 未知图标 '{icon_name}'，可选: {', '.join(sorted(PRESET_ICONS))}")
                    continue
                if sz not in (24, 32):
                    errors.append(f"item[{idx}] {t}: size={sz} 非法（仅支持 24 或 32）")
                    continue
                if x < 0 or y < 0 or x + sz > 128 or y + sz > 64:
                    errors.append(f"item[{idx}] {t}: '{icon_name}' ({sz}x{sz}) at ({x},{y}) 超出 128x64")
                    continue
                sim.draw_icon(x, y, icon_name, sz)
                content_boxes[idx] = (f"icon({icon_name})", x, y, sz, sz)
            else:
                w = int(it.get("w", it.get("size", 0)))
                h = int(it.get("h", it.get("size", 0)))
                if w <= 0 or h <= 0:
                    errors.append(f"item[{idx}] {t}: 缺少 'icon' 或有效宽高 'w'/'h'")
                    continue
                if x < 0 or y < 0 or x + w > 128 or y + h > 64:
                    errors.append(f"item[{idx}] {t}: ({w}x{h}) at ({x},{y}) 超出 128x64")
                    continue
                sim.draw_rect(x, y, w, h, 0)
                content_boxes[idx] = (t, x, y, w, h)
        elif t in ("rect", "round_rect", "clear_rect", "line", "hline", "vline", "circle", "progress", "vbar", "grid", "wave"):
            try:
                if t == "rect":
                    rx, ry, rw, rh = int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"])
                    rf = int(it.get("filled", 0))
                    sim.draw_rect(rx, ry, rw, rh, rf)
                    if rf != 0:
                        invert_bands.append((rx, ry, rw, rh))
                elif t == "round_rect":
                    sim.draw_round_rect(int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"]))
                elif t == "clear_rect":
                    x, y, w, h = (int(it[k]) for k in ("x", "y", "w", "h"))
                    if any(any(row[x:x + w]) for row in sim.vbuf[y:y + h]):
                        errors.append(f"item[{idx}] clear_rect 擦除前面已绘制的有效像素")
                    sim.clear_rect(x, y, w, h)
                elif t == "line":
                    sim.draw_line(int(it["x0"]), int(it["y0"]), int(it["x1"]), int(it["y1"]), int(it.get("dotted", 0)))
                elif t == "hline":
                    sim.draw_line(int(it["x"]), int(it["y"]), int(it["x"]) + int(it["len"]) - 1, int(it["y"]), int(it.get("dotted", 0)))
                elif t == "vline":
                    sim.draw_line(int(it["x"]), int(it["y"]), int(it["x"]), int(it["y"]) + int(it["len"]) - 1, int(it.get("dotted", 0)))
                elif t == "circle":
                    sim.draw_circle(int(it["cx"]), int(it["cy"]), int(it["r"]), int(it.get("filled", 0)))
                elif t == "progress":
                    x, y, w, h, pct = int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"]), int(it["pct"])
                    sim.draw_progress(x, y, w, h, pct)
                    content_boxes[idx] = ("progress", x, y, w, h)
                elif t == "vbar":
                    x, y, w, h, pct = int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"]), int(it["pct"])
                    sim.draw_vbar(x, y, w, h, pct)
                    content_boxes[idx] = ("vbar", x, y, w, h)
                elif t == "grid":
                    sim.draw_grid(int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"]), int(it.get("cols", 4)), int(it.get("rows", 2)))
                elif t == "wave":
                    x, y, w, h = int(it["x"]), int(it["y"]), int(it["w"]), int(it["h"])
                    y_max = int(it.get("y_max", 4095))
                    ref_val = int(it.get("ref_val", 0))
                    samples = it.get("samples") or _sample_wave(str(it.get("wave_kind", "sine")), 64, y_max)
                    sim.draw_wave_ex(x, y, w, h, [int(s) for s in samples], y_max, ref_val)
                    content_boxes[idx] = ("wave", x, y, w, h)
            except KeyError as ke:
                errors.append(f"item[{idx}] {t}: 缺少必填字段 {ke}")
        else:
            errors.append(f"item[{idx}] 未知图元类型 '{t}'，请运行 oled_preview.py --help 查看合法 type（例如 small 应写 small_str）")

    boxes = [(i, box) for i, box in content_boxes.items() if box[3] and box[4]]
    for i, pixels in strokes.items():
        kind = page["items"][i]["type"]
        if any(not (0 <= x < 128 and 0 <= y < 64) for x, y in pixels):
            errors.append(f"item[{i}] {kind}: 绘制像素超出 128x64")
        for j, (label, x, y, w, h) in boxes:
            item = page["items"][j]
            # A scope grid and wave may share the plot. A filled backdrop may
            # precede inverted glyphs entirely contained in it, never a padded row.
            if item["type"] in ("wave", "progress", "vbar", "scroll_bar"):
                continue
            if i < j and item["type"] in ("str", "small_str", "big_str", "str_align",
                                          "small_str_align", "big_str_align", "zh", "zh16"):
                bg = page["items"][i]
                if (kind == "rect" and bg.get("filled") and item.get("invert")
                        and bg["x"] <= x and x + w <= bg["x"] + bg["w"]
                        and bg["y"] <= y and y + h <= bg["y"] + bg["h"]):
                    continue
            if any(x <= px < x + w and y <= py < y + h for px, py in pixels):
                errors.append(f"元素重叠: item[{i}] {kind} 与 item[{j}] {label}({x},{y},{w}x{h})")

    for pos, (i, (n1, x1, y1, w1, h1)) in enumerate(boxes):
        for j, (n2, x2, y2, w2, h2) in boxes[pos + 1:]:
            if x1 < x2 + w2 and x1 + w1 > x2 and y1 < y2 + h2 and y1 + h1 > y2:
                errors.append(f"元素重叠: item[{i}] {n1}({x1},{y1},{w1}x{h1}) 与 item[{j}] {n2}({x2},{y2},{w2}x{h2})")

    return sim.to_image(scale, grid), {"name": page.get("name", "page"), "errors": errors, "warnings": warnings}


def build_sheet(rendered: list[tuple[Image.Image, dict]], scale: int = 3) -> Image.Image:
    cols = 2 if len(rendered) > 1 else 1
    rows = (len(rendered) + cols - 1) // cols
    pw, ph = 128 * scale, 64 * scale
    pad, title_h = 16, 22
    sheet = Image.new("RGB", (cols * (pw + pad) + pad, rows * (ph + title_h + pad) + pad), (24, 28, 34))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 13)
    except Exception:
        font = ImageFont.load_default()
    for idx, (img, rep) in enumerate(rendered):
        c, r = idx % cols, idx // cols
        x0 = pad + c * (pw + pad)
        y0 = pad + r * (ph + title_h + pad)
        status = "OK" if not rep["errors"] else f"ERR({len(rep['errors'])})"
        draw.text((x0, y0), f"{rep['name']} [{status}]", fill=(210, 225, 240), font=font)
        draw.rectangle([x0 - 1, y0 + title_h - 1, x0 + pw, y0 + title_h + ph], outline=(70, 88, 110))
        sheet.paste(img, (x0, y0 + title_h))
    return sheet


# ---------------- 源码静态体检 ----------------

def _strip_c_comments_keep_lines(src: str) -> str:
    out: list[str] = []
    i = 0
    n = len(src)
    in_str = False
    in_chr = False
    while i < n:
        ch = src[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
        elif in_chr:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == "'":
                in_chr = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "'":
            in_chr = True
            out.append(ch)
            i += 1
        elif src[i : i + 2] == "/*":
            out.append("  ")
            i += 2
            while i < n and src[i : i + 2] != "*/":
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
        elif src[i : i + 2] == "//":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_c_args(arg_str: str) -> list[str]:
    args: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    in_chr = False
    i = 0
    while i < len(arg_str):
        ch = arg_str[i]
        if in_str:
            cur.append(ch)
            if ch == "\\" and i + 1 < len(arg_str):
                cur.append(arg_str[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif in_chr:
            cur.append(ch)
            if ch == "\\" and i + 1 < len(arg_str):
                cur.append(arg_str[i + 1])
                i += 2
                continue
            if ch == "'":
                in_chr = False
        else:
            if ch == '"':
                in_str = True
                cur.append(ch)
            elif ch == "'":
                in_chr = True
                cur.append(ch)
            elif ch in "([":
                depth += 1
                cur.append(ch)
            elif ch in ")]":
                depth -= 1
                cur.append(ch)
            elif ch == "," and depth == 0:
                args.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        args.append(tail)
    return args


def _parse_c_string_literal(expr: str) -> str | None:
    s = expr.strip()
    if not s.startswith('"'):
        return None
    parts = re.findall(r'"((?:\\.|[^"\\])*)"', s)
    if not parts:
        return None
    joined = "".join(parts)
    if s != "".join(f'"{p}"' for p in parts) and re.sub(r'"(?:\\.|[^"\\])*"|\s+', "", s):
        return None
    joined = joined.replace('\\"', '"').replace("\\\\", "\\").replace("\\n", " ").replace("\\r", "").replace("\\t", " ")
    return joined


def _parse_uint_literal(expr: str, defines: dict[str, int]) -> int | None:
    return defines.get(expr.strip(), int_literal(expr))


def _collect_string_candidates(clean_src: str) -> dict[str, list[str]]:
    cands: dict[str, list[str]] = {}
    for m in re.finditer(r'\b([A-Za-z_]\w*)\s*=\s*"((?:\\.|[^"\\])*)"\s*;', clean_src):
        cands.setdefault(m.group(1), []).append(m.group(2))
    for m in re.finditer(r'\b([A-Za-z_]\w*)\s*=\s*[^;?\n]+\?\s*"((?:\\.|[^"\\])*)"\s*:\s*"((?:\\.|[^"\\])*)"', clean_src):
        cands.setdefault(m.group(1), []).extend([m.group(2), m.group(3)])
    return cands


_PRINTF_SPEC = re.compile(r"%([+\- #0]*)(\*|\d*)(?:\.(\*|\d*))?(hh|ll|[hljztL])?([diuoxXfFeEgGaAcspn])")


def format_argument_count(fmt: str) -> int | None:
    """Count printf operands including width and precision, or return unknown for unsupported syntax."""
    offset = 0
    count = 0
    while (offset := fmt.find("%", offset)) != -1:
        if fmt.startswith("%%", offset):
            offset += 2
            continue
        spec = _PRINTF_SPEC.match(fmt, offset)
        if not spec:
            return None
        count += 1 + (spec[2] == "*") + (spec[3] == "*")
        offset = spec.end()
    return count


def _estimate_fmt_lengths(fmt: str, var_args: list[str], str_cands: dict[str, list[str]]) -> tuple[int, int, str]:
    """返回 (known_max_len, heuristic_worst_len, sample_known_str)。"""
    known_len = 0
    worst_len = 0
    sample_parts: list[str] = []
    arg_idx = 0
    i = 0
    while i < len(fmt):
        if fmt[i] != "%":
            known_len += 1
            worst_len += 1
            sample_parts.append(fmt[i])
            i += 1
            continue
        if i + 1 < len(fmt) and fmt[i + 1] == "%":
            known_len += 1
            worst_len += 1
            sample_parts.append("%")
            i += 2
            continue
        m = _PRINTF_SPEC.match(fmt[i:])
        if not m:
            known_len += 1
            worst_len += 1
            sample_parts.append("?")
            i += 1
            continue
        width_field, precision_field, conv = m.group(2, 3, 5)
        width = min(int(width_field), 129) if width_field.isdecimal() else 0
        precision = int(precision_field or "0") if precision_field not in (None, "*") else None
        if width_field == "*":
            width = min(abs(int_literal(var_args[arg_idx]) or 0), 129)
            arg_idx += 1
        if precision_field == "*":
            precision = int_literal(var_args[arg_idx])
            if precision is not None and precision < 0:
                precision = None
            arg_idx += 1
        arg_expr = var_args[arg_idx] if arg_idx < len(var_args) else ""
        arg_idx += 1

        if conv == "s":
            lit = _parse_c_string_literal(arg_expr)
            if lit is not None:
                s_val = lit
            else:
                ident = re.sub(r"[^A-Za-z0-9_]", "", arg_expr)
                opts = str_cands.get(ident, [])
                s_val = max(opts, key=len) if opts else ""
            if precision is not None:
                s_val = s_val[:precision]
            if precision_field == "*" and precision is None:
                s_val = ""  # Unknown runtime cap: do not report a guaranteed overflow.
            known_len += max(width, len(s_val))
            worst_len += max(width, len(s_val))
            sample_parts.append(s_val)
        elif conv == "c":
            known_len += max(1, width)
            worst_len += max(1, width)
            sample_parts.append("A")
        elif conv == "n":
            pass
        else:
            min_w = max(0 if precision == 0 else 1, width)
            if precision is not None and conv in "diuoxX":
                min_w = max(min_w, min(precision, 129))
            known_len += min_w
            low = arg_expr.lower()
            if re.search(r"%\s*10u?\b", low):
                hw = 1
            elif re.search(r"%\s*1000u?\s*/\s*100u?\b", low):
                hw = 1
            elif re.search(r"/\s*1000u?\b", low) and any(k in low for k in ("period", "breath", "interval", "cycle", "timeout", "sec", "ms")):
                hw = 1
            elif re.search(r"%\s*100u?\b", low):
                hw = 2
            elif re.search(r"/\s*(?:100|1000)u?\b", low) and any(k in low for k in ("vpp", "avg", "volt", "d1", "d2", "mv")):
                hw = 1
            elif any(k in low for k in ("hz", "freq", "mv", "mm", "raw")):
                hw = 4
            elif any(k in low for k in ("pct", "duty", "temp", "humi")):
                hw = 3
            elif any(k in low for k in ("sec", "min", "hour", "day")):
                hw = 2
            elif any(k in low for k in ("step", "note", "mode", "idx")):
                hw = 1
            else:
                hw = 3
            worst_len += max(min_w, hw)
            sample_parts.append("0" * min_w)
        i += len(m.group(0))
    return known_len, worst_len, "".join(sample_parts)


def _iter_c_top_scopes(clean: str) -> list[tuple[int, str]]:
    scopes: list[tuple[int, str]] = []
    n = len(clean)
    i = 0
    depth = 0
    scope_start = -1
    in_str = False
    in_chr = False
    while i < n:
        ch = clean[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif in_chr:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "'":
                in_chr = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "'":
                in_chr = True
            elif ch == "{":
                if depth == 0:
                    prefix = clean[max(0, i - 64) : i].rstrip()
                    if not prefix.endswith("=") and not re.search(r"\b(?:struct|enum|union)\b[^{;]*$", prefix):
                        scope_start = i
                    else:
                        scope_start = -1
                depth += 1
            elif ch == "}":
                if depth > 0:
                    depth -= 1
                    if depth == 0 and scope_start >= 0:
                        scopes.append((scope_start, clean[scope_start : i + 1]))
                        scope_start = -1
        i += 1
    return scopes if scopes else [(0, clean)]


OLED_CHINESE_HINT = "（中文请用 PlanFonts.h 或 gen_oled_font.py + OledUi_DrawGlyphs16x16）"


def audit_oled_source(src: str) -> dict:
    clean = active_c(src)
    raw_defs = object_macros(active_c(src, definite=True))
    defines = {name: value for name in raw_defs if (value := int_literal(resolve_token(name, raw_defs))) is not None}
    str_cands = _collect_string_candidates(clean)
    literal_formats = {}
    for match in re.finditer(
        r'(?m)^[ \t]*#\s*define\s+(\w+)[ \t]+([^\n]+)|'
        r'\bconst\s+char\s+(?:\*\s*const\s+)?(\w+)\s*(?:\[\s*\])?\s*=\s*([^;]+);',
        active_c(src, definite=True),
    ):
        name, expr = (match[1], match[2]) if match[1] else (match[3], match[4])
        value = _parse_c_string_literal(expr)
        if value is not None:
            literal_formats[name] = value

    errors: list[dict] = []
    warnings: list[dict] = []

    def check_ascii(fn: str, line: int, value: str | None) -> None:
        if value is not None and any(not 32 <= ord(char) <= 126 for char in value):
            errors.append({"code": "HW_OLED_NON_ASCII", "line": line,
                           "msg": f"{fn} 字符串含 ASCII 字库不能显示的字符{OLED_CHINESE_HINT}"})

    def review_format(fn: str, line: int, expression: str, values: list[str], cols: int) -> None:
        fmt = literal_formats.get(expression, _parse_c_string_literal(expression))
        if fmt is None:
            if not values and re.fullmatch(r"[A-Za-z_]\w*", expression):
                errors.append({"code": "HW_OLED_DOUBLE_FORMAT", "line": line,
                               "msg": f'{fn} 使用未解析的格式变量；若内容是成品文本，请用 "%s", {expression}'})
            else:
                warnings.append({"code": "HW_OLED_DYNAMIC_FORMAT", "line": line, "msg": f"{fn} 格式来源未知，需核对转换占位符"})
            return
        count = format_argument_count(fmt)
        if count is None:
            warnings.append({"code": "HW_OLED_FORMAT_UNCHECKED", "line": line, "msg": f"{fn} 含未识别的格式语法"})
            return
        if count > len(values):
            errors.append({"code": "HW_OLED_FORMAT_ARGS", "line": line,
                           "msg": f"{fn} 格式需要 {count} 个参数，实际只有 {len(values)} 个"})
            return
        check_ascii(fn, line, fmt)
        if re.search(r"(?<!%)%[^%a-zA-Z]*s", fmt):
            for value in values:
                literal = _parse_c_string_literal(value)
                if literal is not None and any(ord(char) > 126 for char in literal):
                    check_ascii(fn, line, literal)
                    break
        known, worst, sample = _estimate_fmt_lengths(fmt, values, str_cands)
        if known > cols:
            errors.append({"code": "HW_OLED_TEXT_OVERFLOW", "line": line,
                           "msg": f'{fn} 已知文本场景超宽截断: "{sample}" ({known} > {cols} 列)'})
        elif worst > cols:
            warnings.append({"code": "HW_OLED_TEXT_MAY_OVERFLOW", "line": line,
                             "msg": f"{fn} 动态文本可能超 {cols} 列: {fmt}"})

    for fn, offset, args in iter_calls(clean, r"OledUi_Draw\w+"):
        line_no = clean.count("\n", 0, offset) + 1

        if fn in ("OledUi_DrawRow", "OledUi_DrawRowInvert", "OledUi_DrawSmallRow", "OledUi_DrawSmallRowInvert"):
            if len(args) < 2:
                continue
            r = _parse_uint_literal(args[0], defines)
            is_small = "Small" in fn
            max_r = 7 if is_small else 3
            max_cols = 21 if is_small else 16
            if r is not None and not 0 <= r <= max_r:
                errors.append({"code": "HW_OLED_ROW_RANGE", "line": line_no, "msg": f"{fn} 行号 {r} 越界 (应为 0..{max_r})"})
            review_format(fn, line_no, args[1], args[2:], max_cols)

        elif fn in ("OledUi_DrawSplitRow", "OledUi_DrawSplitSmallRow"):
            if len(args) < 4:
                continue
            r = _parse_uint_literal(args[0], defines)
            for text in args[2:4]:
                check_ascii(fn, line_no, _parse_c_string_literal(text))
            max_r = 7 if "Small" in fn else 3
            if r is not None and not 0 <= r <= max_r:
                errors.append({"code": "HW_OLED_ROW_RANGE", "line": line_no, "msg": f"{fn} 行号 {r} 越界 (应为 0..{max_r})"})

        elif fn == "OledUi_DrawSplitBar":
            if len(args) < 6:
                continue
            for text in args[4:6]:
                check_ascii(fn, line_no, _parse_c_string_literal(text))
            x = _parse_uint_literal(args[0], defines)
            y = _parse_uint_literal(args[1], defines)
            if x is not None and not 0 <= x < 128:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} x={x} 超出 0..127"})
            if y is not None and not 0 <= y <= 48:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} y={y} 超出 0..48"})

        elif fn in ("OledUi_DrawStr", "OledUi_DrawSmallStr", "OledUi_DrawBigStr"):
            if len(args) < 4:
                continue
            x = _parse_uint_literal(args[0], defines)
            y = _parse_uint_literal(args[1], defines)
            cw = 6 if "Small" in fn else (16 if "Big" in fn else 8)
            ch_h = 8 if "Small" in fn else (32 if "Big" in fn else 16)
            if x is not None and not 0 <= x < 128:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} x={x} 超出 0..127"})
            if y is not None and not 0 <= y <= 64 - ch_h:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} y={y} + {ch_h} > 64"})
            lit = _parse_c_string_literal(args[2])
            check_ascii(fn, line_no, lit)
            if lit is not None and x is not None and x + len(lit) * cw > 128:
                errors.append({"code": "HW_OLED_TEXT_OVERFLOW", "line": line_no, "msg": f"{fn} \"{lit}\" 宽 {len(lit)*cw}px 从 x={x} 起超出 128px"})

        elif fn in ("OledUi_DrawStrFmt", "OledUi_DrawSmallStrFmt", "OledUi_DrawBigStrFmt",
                    "OledUi_DrawStrAlign", "OledUi_DrawSmallStrAlign", "OledUi_DrawBigStrAlign"):
            if len(args) < 4:
                continue
            is_align = "Align" in fn
            x = 0 if is_align else _parse_uint_literal(args[0], defines)
            y = _parse_uint_literal(args[0 if is_align else 1], defines)
            cw = 6 if "Small" in fn else (16 if "Big" in fn else 8)
            ch_h = 8 if "Small" in fn else (32 if "Big" in fn else 16)
            if x is not None and not 0 <= x < 128:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} x={x} 超出 0..127"})
            if y is not None and not 0 <= y <= 64 - ch_h:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} y={y} + {ch_h} > 64"})
            max_cols = (128 - x) // cw if x is not None and 0 <= x < 128 else 128 // cw
            review_format(fn, line_no, args[3], args[4:], max_cols)

        elif fn in ("OledUi_DrawGlyphs16x16", "OledUi_DrawGlyphs16x16Ex", "OledUi_DrawBitmap16x16", "OledUi_DrawBitmap16x16Ex"):
            if len(args) < 3:
                continue
            x = _parse_uint_literal(args[0], defines)
            y = _parse_uint_literal(args[1], defines)
            if x is not None and not 0 <= x < 128:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} x={x} 超出 0..127"})
            if y is not None and not 0 <= y <= 48:
                errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} y={y} 超出 0..48"})
            if "Glyphs" in fn and len(args) >= 4:
                cnt = _parse_uint_literal(args[3], defines)
                if x is not None and cnt is not None and x + cnt * 16 > 128:
                    errors.append({"code": "HW_OLED_COORD_OOB", "line": line_no, "msg": f"{fn} x={x} + {cnt}*16 > 128"})

    for base_off, scope in _iter_c_top_scopes(clean):
        s_inv_rows: set[int] = set()
        for rm in re.finditer(r"\bOledUi_DrawRowInvert\s*\(\s*([^,]+)\s*,", scope):
            r = _parse_uint_literal(rm.group(1), defines)
            if r is not None:
                s_inv_rows.add(r)
        for zm in re.finditer(r"\bOledUi_Draw(?:Glyphs|Bitmap)16x16\s*\(\s*[^,]+\s*,\s*([^,]+)\s*,", scope):
            y = _parse_uint_literal(zm.group(1), defines)
            if y is not None and (y // 16) in s_inv_rows:
                ln = clean.count("\n", 0, base_off + zm.start()) + 1
                warnings.append({"code": "HW_OLED_INVERT_ZH", "line": ln, "msg": f"y={y} 存在 DrawRowInvert，透明汉字会隐身，请改用 OledUi_DrawGlyphs16x16Ex(..., 1U)"})

        has_scrollbar = bool(re.search(r"\bOledUi_DrawScrollBar\s*\(|\bOledUi_DrawVLine\s*\(\s*(?:125|126|127)[Uu]?\b", scope))
        if has_scrollbar:
            for sm in re.finditer(r"\b(OledUi_DrawSplitRow|OledUi_DrawRowInvert)\s*\(\s*([^,]+)\s*,", scope):
                r = _parse_uint_literal(sm.group(2), defines)
                if r == 0:
                    continue
                ln = clean.count("\n", 0, base_off + sm.start()) + 1
                warnings.append({"code": "HW_OLED_SPLITROW_SCROLLBAR", "line": ln, "msg": f"全宽 {sm.group(1)} 会覆盖右侧滚动条且固定 Y=r*16，带滚动条或 Y=8/24/40 菜单行请改用 OledUi_DrawSplitBar(0U, y, 123U, ...)"})

        ex_zh_m = re.search(r"\bOledUi_Draw(?:Glyphs|Bitmap)16x16Ex\s*\([^;{}]*,\s*1[Uu]?\s*\)", scope)
        if ex_zh_m:
            has_bg_fill = bool(re.search(r"\bOledUi_DrawRect\s*\(\s*0[Uu]?\s*,\s*(?:0|16|32|48|\w+)[Uu]?\s*,\s*128[Uu]?\s*,\s*16[Uu]?\s*,\s*1[Uu]?\s*\)", scope))
            has_inv_row = bool(re.search(r"\bOledUi_Draw(?:RowInvert|SplitRow|SplitBar)\s*\(", scope))
            if not has_bg_fill and not has_inv_row:
                ln = clean.count("\n", 0, base_off + ex_zh_m.start()) + 1
                warnings.append({"code": "HW_OLED_INVERT_ZH_BG", "line": ln, "msg": "反白汉字周边空白区建议先用 OledUi_DrawRect(0U, y, 128U, 16U, 1U) 铺通栏白底，避免右侧留黑块"})

    return {"errors": errors, "warnings": warnings}


PLAN_FONT_MARKER = "/* STM32 PLAN generated fonts */"


def emit_plan_fonts(pages: list[dict], target: Path) -> dict[str, str]:
    texts = dict.fromkeys(
        item["text"]
        for page in pages for item in page["items"]
        if (item.get("type") == "zh16" or (item.get("type") == "zh" and item.get("size", 16) == 16))
        and item.get("text")
    )
    sections = [PLAN_FONT_MARKER, "#ifndef STM32_PLAN_FONTS_H", "#define STM32_PLAN_FONTS_H", "#include <stdint.h>"]
    names = {}
    if texts:
        font = load_font(15)
        chars = {ch: render_char_16x16(ch, font) for ch in dict.fromkeys("".join(texts))}
        for text in texts:
            name = "PlanFont_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12].upper()
            names[text] = name
            sections.append(format_glyph_block(text, [chars[ch] for ch in text], name))
    sections.append("#endif")
    with generated_file_lock(target):
        if target.exists() and not target.read_bytes().decode("utf-8-sig").startswith(PLAN_FONT_MARKER):
            raise ValueError(f"{target} 不是预览生成的头文件；请指定独立输出路径")
        write_text_atomic(target, "\n\n".join(sections) + "\n")
    return names


def main() -> int:
    epilog = (
        'JSON 结构（多行缩进）: {"pages": [{"name": "P0", "items": [...]}]}\n'
        "合法图元 type 与字段:\n"
        "  row / row_invert: row(0..3), text | small_row / small_row_invert: row(0..7), text\n"
        "  split_row / split_small_row: row, left, right (禁写 l/r) | split_bar: x, y, w, left, right, invert\n"
        "  str / small_str / big_str (非 small): x, y, text, invert | *_align: align(left|center|right), y, text\n"
        "  zh16 / zh: x, y, text(纯中文,中英混排拆str+zh16), size(16), invert | icon / bitmap: x, y, icon(radar|scope|...), size(24|32)\n"
        "  arc: cx, cy, r, start_deg(0=右,90=上,180=左), end_deg, dotted | line: x0, y0, x1, y1, dotted\n"
        "  hline/vline: x, y, len, dotted | rect/round_rect/clear_rect: x, y, w, h | circle: cx, cy, r\n"
        "  progress/vbar: x, y, w, h, pct | grid: x, y, w, h, cols, rows | wave: x, y, w, h, y_max, ref_val\n"
        "内置预设: --list-presets / --preset <名>（按需拉骨架自由修改）\n"
    )
    parser = argparse.ArgumentParser(
        description="OLED 128x64 布局预览与源码静态体检，中文使用预览字体，实物可读性另验",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=epilog,
    )
    parser.add_argument("input", nargs="?", default="", help="JSON 布局文件路径")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list-presets", action="store_true", help="列出内置预设及名称")
    mode.add_argument("--preset", help="用 L9 或完整名称输出单页示例 JSON；重定向后可修改并渲染")
    mode.add_argument("--from-main", help="对 User/main.c 做静态体检；不生成图像")
    parser.add_argument("--png", default="", help="输出单页 PNG 路径")
    parser.add_argument("--emit-font", type=Path, metavar="OUTPUT.h", help="扫描全部页的 zh16，导出稳定命名的 16x16 字模头")
    parser.add_argument("--sheet", default="", help="多页拼图总览 PNG 路径")
    parser.add_argument("--scale", type=int, default=4, help="像素放大倍数 1..16 (默认 4)")
    parser.add_argument("--grid", action="store_true", help="叠加 8x8 页网格")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出体检结果")
    parser.add_argument("--strict", action="store_true", help="发现错误或警告时返回 1；读入或参数错误返回 2")
    args = parser.parse_args()
    auxiliary = args.list_presets or args.preset is not None or args.from_main is not None
    if not 1 <= args.scale <= 16:
        parser.error("--scale 须为 1..16")
    if auxiliary and (args.input or args.png or args.sheet or args.grid or args.emit_font):
        parser.error("预设查询和源码检查不能与 JSON 布局渲染参数混用")
    if args.preset is not None and not args.preset.strip():
        parser.error("--preset 需要 L9 或完整名称")
    if args.from_main == "":
        parser.error("--from-main 需要 User/main.c 路径")

    def read_input(path: Path, *, source: bool = False) -> str:
        try:
            raw = path.read_bytes()
            return decode_text(raw) if source else raw.decode("utf-8-sig")
        except (OSError, UnicodeError) as error:
            parser.error(f"读取 {path} 失败: {error}")

    def read_json(path: Path) -> dict:
        try:
            data = json.loads(read_input(path))
        except json.JSONDecodeError as error:
            parser.error(f"{path} JSON 第 {error.lineno} 行第 {error.colno} 列: {error.msg}")
        if not isinstance(data, dict):
            parser.error(f"{path} 顶层须为 JSON 对象")
        return data

    blueprints_path = Path(__file__).resolve().parents[1] / "examples" / "oled_blueprints.json"
    preset_hints = {
        "L1_TITLE_MIX": "反白双栏顶栏+中英混排+底栏",
        "L2_DASH_BIG": "小字顶栏+16x32大字+进度条",
        "L3_DUAL_CARD": "双圆角卡片(温湿度/双通道)",
        "L4_QUAD_GRID": "2x2网格四参数监控面板",
        "L5_SCROLL_MENU": "3条split_bar+右侧滚动条菜单",
        "L6_SCOPE_COMPACT": "顶栏常驻-70-+波形参数+grid+wave",
        "L7_VBAR_CHART": "7根竖条柱状图(乐谱/频谱)",
        "L8_ALARM_STATUS": "状态圆点+主读数+进度条+底栏",
        "L9_SCOPE_ZH_PERSIST": "中文波形标题+右上常驻-70-+3V/0V刻度",
        "L10_CONTEST_HOME": "综合主页(校训+反白倒计时+串口+底栏)",
    }

    if args.list_presets:
        bp_data = read_json(blueprints_path)
        for pg in bp_data.get("pages", []):
            name = pg.get("name", "")
            print(f"{name}: {preset_hints.get(name, 'OLED 实战蓝图')}")
        return 0

    if args.preset:
        bp_data = read_json(blueprints_path)
        q = args.preset.strip().lower()
        pages_bp = bp_data.get("pages", [])
        hit = next((pg for pg in pages_bp if pg.get("name", "").lower() == q), None)
        if hit is None:
            matches = [pg for pg in pages_bp if pg.get("name", "").lower().split("_", 1)[0] == q]
            hit = matches[0] if len(matches) == 1 else None
        if hit is None:
            opts = ", ".join(pg.get("name", "") for pg in pages_bp)
            print(f"未找到预设 '{args.preset}'，可选: {opts}", file=sys.stderr)
            return 1
        print(json.dumps({"pages": [hit]}, ensure_ascii=False, indent=2))
        return 0

    if args.from_main:
        src = read_input(Path(args.from_main), source=True)
        rep = audit_oled_source(src)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            for e in rep["errors"]:
                print(f"ERROR L{e['line']} [{e['code']}]: {e['msg']}")
            for w in rep["warnings"]:
                print(f"WARN  L{w['line']} [{w['code']}]: {w['msg']}")
            if not rep["errors"] and not rep["warnings"]:
                print("OLED_SOURCE_AUDIT: PASS (0 errors, 0 warnings)")
        return 1 if args.strict and (rep["errors"] or rep["warnings"]) else 0

    if not args.input:
        parser.error("请提供 JSON 布局文件或 --from-main 路径")

    data = read_json(Path(args.input))
    pages = data.get("pages", [data])
    if not isinstance(pages, list) or not pages or any(not isinstance(p, dict) for p in pages):
        parser.error("pages 须为非空的页面对象数组")
    if args.emit_font and args.emit_font.suffix.lower() != ".h":
        parser.error("--emit-font 需要 .h 路径")
    output_paths = [Path(name).resolve() for name in (args.png, args.sheet, args.emit_font) if name]
    if len(set(output_paths + [Path(args.input).resolve()])) != len(output_paths) + 1:
        parser.error("输入和各输出必须使用不同文件")
    rendered = [render_page(p, scale=args.scale, grid=args.grid) for p in pages]
    reports = [report for _, report in rendered]
    has_errors = any(report["errors"] for report in reports)
    has_issues = has_errors or any(report["warnings"] for report in reports)
    names = None
    if not (args.strict and has_issues):
        try:
            for name, sheet in ((args.png, False), (args.sheet, True)):
                if not name:
                    continue
                path = Path(name)
                picture = build_sheet(rendered, scale=args.scale) if sheet else rendered[0][0]
                with atomic_output(path) as temporary:
                    picture.save(temporary, format="PNG")
                if not args.json:
                    print(f"PREVIEW_PNG: {path.resolve()}")
            if args.emit_font and not has_errors:
                names = emit_plan_fonts(pages, args.emit_font)
                if not args.json:
                    print(f"PLAN_FONTS: {args.emit_font} ({len(names)} 段)")
                    for segment, symbol in names.items():
                        print(f"  {segment} -> {symbol}, {symbol.upper()}_COUNT")
        except (OSError, ValueError) as error:
            parser.error(f"无法保存预览产物：{error}。若目标被占用，请关闭预览/编辑器后重试。")

    if args.json:
        print(json.dumps({"pages": reports, **({"fonts": names} if names is not None else {})}, ensure_ascii=False, indent=2))
    else:
        for r in reports:
            print(f"[{r['name']}] errors={len(r['errors'])} warnings={len(r['warnings'])}")
            for e in r["errors"]:
                print(f"  ERROR: {e}")
            for w in r["warnings"]:
                print(f"  WARN:  {w}")
    return 1 if (args.strict and has_issues) or (args.emit_font and has_errors) else 0


if __name__ == "__main__":
    sys.exit(main())
