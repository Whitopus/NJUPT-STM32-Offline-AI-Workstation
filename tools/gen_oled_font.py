import argparse
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from file_io import generated_file_lock, write_text_atomic

FONT_MAP = {
    "simsun": [r"C:\Windows\Fonts\simsun.ttc"],
    "simhei": [r"C:\Windows\Fonts\simhei.ttf"],
    "msyh": [r"C:\Windows\Fonts\msyh.ttc"],
}

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
]


def load_font(size: int = 16, family: str = "auto") -> ImageFont.FreeTypeFont:
    candidates = FONT_CANDIDATES
    if family in FONT_MAP:
        candidates = FONT_MAP[family] + FONT_CANDIDATES
    elif family == "auto" and size >= 24:
        candidates = [r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simsun.ttc"]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size=size)
        except OSError:
            continue
    raise FileNotFoundError("未找到 Windows 中文字体 (simsun.ttc / simhei.ttf / msyh.ttc)")


def _visible_threshold(img: Image.Image, threshold: int, text: str) -> int:
    peak = img.getextrema()[1]
    if not peak:
        raise ValueError(f"{text!r} 字模无可见像素，请检查字体、字号或空白字符")
    return max(1, peak // 2) if peak < threshold else max(1, threshold)


def render_char_16x16(ch: str, font: ImageFont.FreeTypeFont, threshold: int = 110) -> list[int]:
    img = Image.new("L", (16, 16), 0)
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), ch, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    ox = (16 - w) // 2 - bbox[0]
    oy = (16 - h) // 2 - bbox[1]
    draw.text((ox, oy), ch, fill=255, font=font)

    threshold = _visible_threshold(img, threshold, ch)
    rows = []
    for y in range(16):
        val = 0
        for x in range(16):
            if img.getpixel((x, y)) >= threshold:
                val |= 1 << (15 - x)
        rows.append(val)
    return rows


def render_char_nxn(ch: str, font: ImageFont.FreeTypeFont, size: int, threshold: int = 110) -> list[int]:
    img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), ch, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    ox = (size - w) // 2 - bbox[0]
    oy = (size - h) // 2 - bbox[1]
    draw.text((ox, oy), ch, fill=255, font=font)

    threshold = _visible_threshold(img, threshold, ch)
    row_bytes = (size + 7) // 8
    out: list[int] = []
    for y in range(size):
        for rb in range(row_bytes):
            b = 0
            for bit in range(8):
                x = rb * 8 + bit
                if x < size and img.getpixel((x, y)) >= threshold:
                    b |= 1 << (7 - bit)
            out.append(b)
    return out


def render_text_strip(text: str, font: ImageFont.FreeTypeFont, size: int, threshold: int = 110) -> tuple[int, int, list[int]]:
    total_w = max(1, len(text)) * size
    if not text.strip():
        raise ValueError("整条文字无可见字符")
    cells = [render_char_nxn(ch, font, size, threshold) if not ch.isspace() else None for ch in text]
    stride = (size + 7) // 8
    row_bytes = (total_w + 7) // 8
    out: list[int] = []
    for y in range(size):
        for rb in range(row_bytes):
            b = 0
            for bit in range(8):
                x = rb * 8 + bit
                if x >= total_w:
                    break
                cell = cells[x // size]
                col = x % size
                if cell and cell[y * stride + col // 8] & (128 >> (col % 8)):
                    b |= 1 << (7 - bit)
            out.append(b)
    return total_w, size, out


def render_image_bitmap(img_path: Path, w: int, h: int, threshold: int = 128, invert: bool = False) -> list[int]:
    raw_img = Image.open(img_path)
    if raw_img.mode in ("RGBA", "LA") or (raw_img.mode == "P" and "transparency" in raw_img.info):
        rgba = raw_img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        raw_img = Image.alpha_composite(bg, rgba).convert("RGB")
    img = raw_img.convert("L").resize((w, h), Image.Resampling.BILINEAR)
    if invert:
        img = img.point(lambda px: 255 - px)
        threshold = 256 - threshold
    threshold = _visible_threshold(img, threshold, str(img_path))
    row_bytes = (w + 7) // 8
    out: list[int] = []
    for y in range(h):
        for rb in range(row_bytes):
            b = 0
            for bit in range(8):
                x = rb * 8 + bit
                if x < w:
                    px = img.getpixel((x, y))
                    on = px >= threshold
                    if on:
                        b |= 1 << (7 - bit)
            out.append(b)
    return out


FONT_FILE_MARKER = "STM32 OLED generated font"


def _comment(text: str) -> str:
    return text.replace("*/", "* /").replace("\\", "＼").replace("\r", " ").replace("\n", " ")


def format_glyph_block(text: str, glyphs: list[list[int]], array_name: str) -> str:
    lines = [
        f"/* {_comment(text)} -> {array_name} (16x16 MSB-first) */",
        f"#define {array_name.upper()}_COUNT {len(glyphs)}U",
        f"static const uint16_t {array_name}[{len(glyphs)}][16] = {{",
    ]
    for ch, rows in zip(text, glyphs):
        hex_str = ", ".join(f"0x{value:04X}" for value in rows)
        lines.append(f"    {{{hex_str}}}, /* {_comment(ch)} */")
    lines.append("};")
    return "\n".join(lines)


def format_header(text: str, glyphs: list[list[int]], array_name: str) -> str:
    guard = f"OLED_FONT_{array_name.upper()}_H"
    return (f"/* {FONT_FILE_MARKER} */\n#ifndef {guard}\n#define {guard}\n#include <stdint.h>\n\n"
            + format_glyph_block(text, glyphs, array_name) + "\n\n#endif\n")


def save_font_header(path: Path, header: str, name: str, append: bool) -> None:
    with generated_file_lock(path):
        original = path.read_bytes() if path.exists() else None
        if original is not None and original.removeprefix(b"\xef\xbb\xbf").startswith(b"/* STM32 PLAN generated fonts */"):
            raise ValueError("PLAN 字模由预览生成，请把临时字模写到独立文件")
        if append and original is not None:
            previous = original.decode("utf-8-sig")
            generated = previous.startswith(f"/* {FONT_FILE_MARKER} */") or (
                re.match(r"#ifndef __\w+_H\s*\n#define __\w+_H", previous) and "/* 离线" in previous and "取模:" in previous
            )
            if not generated or not previous.rstrip().endswith("#endif"):
                raise ValueError("追加目标须为 gen_oled_font.py 生成的独立字模头文件")
            if re.search(rf"\b{name.upper()}_(?:COUNT|W|SIZE|H)\b|\b{name}\s*\[", previous):
                raise ValueError(f"字模数组或宏已存在：{name}，请使用不同的 --name")
            header = previous.rstrip() + "\n\n" + header
        write_text_atomic(path, header)


def format_nxn_header(text: str, glyphs: list[list[int]], size: int, array_name: str) -> str:
    guard = f"__{array_name.upper()}_H"
    stride = len(glyphs[0]) if glyphs else 0
    lines = [
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stdint.h>",
        "",
        f"/* 离线取模文本: {_comment(text)} ({size}x{size} MSB-first, 配合 OledUi_DrawBitmapEx(x+i*{size}, y, {size}U, {size}U, {array_name}[i], invert) 使用) */",
        f"#define {array_name.upper()}_COUNT {len(glyphs)}U",
        f"#define {array_name.upper()}_SIZE {size}U",
        f"#define {array_name.upper()}_STRIDE {stride}U",
        "",
        f"static const uint8_t {array_name}[{len(glyphs)}][{stride}] = {{",
    ]
    for idx, data in enumerate(glyphs):
        hex_str = ", ".join(f"0x{b:02X}" for b in data)
        lines.append(f"    {{{hex_str}}}, /* {_comment(text[idx])} */")
    lines.append("};")
    lines.append("")
    lines.append("#endif")
    return "\n".join(lines) + "\n"


def format_bitmap_header(img_name: str, data: list[int], w: int, h: int, array_name: str) -> str:
    guard = f"__{array_name.upper()}_H"
    row_bytes = (w + 7) // 8
    lines = [
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stdint.h>",
        "",
        f"/* 离线图片取模: {_comment(img_name)} ({w}x{h} MSB-first, 配合 OledUi_DrawBitmap / OledUi_DrawBitmapEx 使用) */",
        f"#define {array_name.upper()}_W {w}U",
        f"#define {array_name.upper()}_H {h}U",
        "",
        f"static const uint8_t {array_name}[{len(data)}] = {{",
    ]
    for r in range(h):
        chunk = data[r * row_bytes : (r + 1) * row_bytes]
        lines.append("    " + ", ".join(f"0x{b:02X}" for b in chunk) + ",")
    lines.append("};")
    lines.append("")
    lines.append("#endif")
    return "\n".join(lines) + "\n"


def _print_bitmap_preview(title: str, data: list[int], w: int, h: int) -> None:
    row_bytes = (w + 7) // 8
    print(f"--- [{title} {w}x{h}] ---")
    for y in range(h):
        row_s = []
        for x in range(w):
            b = data[y * row_bytes + (x >> 3)]
            row_s.append("#" if (b & (1 << (7 - (x & 7)))) else ".")
        print("".join(row_s))


def main() -> int:
    parser = argparse.ArgumentParser(description="离线 OLED 中文(任意字号)/整行位图/图片取模工具")
    parser.add_argument("text", nargs="?", default="", help="要取模的中文或符号字符串")
    parser.add_argument("--image", default="", help="要取模的图片路径 (PNG/JPG/BMP)")
    parser.add_argument("--w", type=int, default=32, help="图片目标宽度 (默认 32)")
    parser.add_argument("--h", type=int, default=32, help="图片目标高度 (默认 32)")
    parser.add_argument("--size", type=int, default=16, help="中文字号 8..64 (默认 16)")
    parser.add_argument("--mode", choices=("glyph", "strip"), default="glyph", help="glyph=逐字数组, strip=整行位图")
    parser.add_argument("--font", choices=("auto", "simsun", "simhei", "msyh"), default="auto", help="字体家族")
    parser.add_argument("--threshold", type=int, default=None, help="二值化阈值 0..255 (文字默认110, 图片默认128)")
    parser.add_argument("--invert", action="store_true", help="反转图片黑白")
    parser.add_argument("--name", default="CustomGlyphs", help="C 数组名 (默认 CustomGlyphs)")
    parser.add_argument("--out", default="", help="输出 .h 文件路径")
    parser.add_argument("--append", action="store_true", help="向 --out 的独立字模头追加新数组，要求独立 --name；可首次创建")
    parser.add_argument("--preview", action="store_true", help="在终端打印 ASCII 点阵预览")
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.name):
        parser.error("--name 需要合法的 C 标识符")
    if args.append and (not args.out or args.name == "CustomGlyphs"):
        parser.error("--append 需要 --out 和不同的 --name")
    if args.out and Path(args.out).suffix.lower() != ".h":
        parser.error("--out 需要 .h 路径")
    if args.image and args.text:
        parser.error("文字参数和 --image 二选一")
    if args.image and not (1 <= args.w <= 128 and 1 <= args.h <= 64):
        parser.error("图片尺寸须在 128x64 屏幕范围内")
    if args.threshold is not None and not 0 <= args.threshold <= 255:
        parser.error("--threshold 须在 0..255")
    if args.size < 8 or args.size > 64:
        parser.error("--size 必须在 8..64 之间")

    if args.image:
        img_path = Path(args.image)
        if args.out and img_path.resolve() == Path(args.out).resolve():
            parser.error("图片输入和头文件输出必须不同")
        if not img_path.exists():
            parser.error(f"图片不存在: {img_path}")
        thr = 128 if args.threshold is None else args.threshold
        data = render_image_bitmap(img_path, args.w, args.h, thr, args.invert)
        if args.preview:
            _print_bitmap_preview(img_path.name, data, args.w, args.h)
        header = format_bitmap_header(img_path.name, data, args.w, args.h, args.name)
    elif args.text:
        thr = 110 if args.threshold is None else args.threshold
        font_px = 15 if args.size == 16 else max(8, args.size - 1)
        font = load_font(font_px, args.font)
        if args.mode == "strip":
            w, h, data = render_text_strip(args.text, font, args.size, thr)
            if w > 128:
                print(f"[WARN] strip 宽度 {w}px > 128px 屏宽，OledUi_DrawBitmap 可能越界，建议分段", file=sys.stderr)
            if args.preview:
                _print_bitmap_preview(args.text, data, w, h)
            header = format_bitmap_header(args.text, data, w, h, args.name)
        elif args.size == 16:
            glyphs = [render_char_16x16(ch, font, thr) for ch in args.text]
            if args.preview:
                for idx, rows in enumerate(glyphs):
                    print(f"--- [{args.text[idx]}] ---")
                    for r in rows:
                        print("".join("#" if (r & (1 << (15 - c))) else "." for c in range(16)))
            header = format_header(args.text, glyphs, args.name)
        else:
            glyphs = [render_char_nxn(ch, font, args.size, thr) for ch in args.text]
            if args.preview:
                for idx, data in enumerate(glyphs):
                    _print_bitmap_preview(args.text[idx], data, args.size, args.size)
            header = format_nxn_header(args.text, glyphs, args.size, args.name)
    else:
        parser.error("请提供 text 字符串或 --image 图片路径")

    if args.out:
        out_path = Path(args.out)
        save_font_header(out_path, header, args.name, args.append)
        print(f"Generated: {out_path}")
    elif not args.preview:
        print(header)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"字模操作失败：{error}", file=sys.stderr)
        sys.exit(2)
