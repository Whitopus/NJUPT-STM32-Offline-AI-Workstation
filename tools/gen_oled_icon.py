import argparse
from file_io import write_text_atomic
import sys
from pathlib import Path
from PIL import Image, ImageDraw


def _draw_tower(d: ImageDraw.ImageDraw, s: int) -> None:
    cx = s // 2
    d.line([(cx, int(s * 0.25)), (int(s * 0.28), int(s * 0.90))], fill=1, width=2)
    d.line([(cx, int(s * 0.25)), (int(s * 0.72), int(s * 0.90))], fill=1, width=2)
    d.line([(int(s * 0.34), int(s * 0.65)), (int(s * 0.66), int(s * 0.65))], fill=1, width=2)
    d.line([(int(s * 0.22), int(s * 0.90)), (int(s * 0.78), int(s * 0.90))], fill=1, width=2)
    d.ellipse([cx - 2, int(s * 0.16), cx + 2, int(s * 0.16) + 4], fill=1)
    d.arc([int(s * 0.15), int(s * 0.05), int(s * 0.85), int(s * 0.55)], 210, 330, fill=1, width=2)


def _draw_note(d: ImageDraw.ImageDraw, s: int) -> None:
    d.ellipse([int(s * 0.18), int(s * 0.62), int(s * 0.44), int(s * 0.86)], fill=1)
    d.ellipse([int(s * 0.56), int(s * 0.54), int(s * 0.82), int(s * 0.78)], fill=1)
    d.line([(int(s * 0.42), int(s * 0.72)), (int(s * 0.42), int(s * 0.18))], fill=1, width=2)
    d.line([(int(s * 0.80), int(s * 0.64)), (int(s * 0.80), int(s * 0.12))], fill=1, width=2)
    d.line([(int(s * 0.42), int(s * 0.18)), (int(s * 0.80), int(s * 0.12))], fill=1, width=3)


def _draw_shield(d: ImageDraw.ImageDraw, s: int) -> None:
    pts = [
        (int(s * 0.50), int(s * 0.08)),
        (int(s * 0.85), int(s * 0.22)),
        (int(s * 0.80), int(s * 0.62)),
        (int(s * 0.50), int(s * 0.92)),
        (int(s * 0.20), int(s * 0.62)),
        (int(s * 0.15), int(s * 0.22)),
    ]
    d.polygon(pts, outline=1, width=2)
    d.line([(int(s * 0.34), int(s * 0.50)), (int(s * 0.46), int(s * 0.64))], fill=1, width=2)
    d.line([(int(s * 0.46), int(s * 0.64)), (int(s * 0.68), int(s * 0.36))], fill=1, width=2)


def _draw_lock(d: ImageDraw.ImageDraw, s: int) -> None:
    d.arc([int(s * 0.28), int(s * 0.10), int(s * 0.72), int(s * 0.52)], 180, 360, fill=1, width=2)
    d.rectangle([int(s * 0.20), int(s * 0.42), int(s * 0.80), int(s * 0.88)], outline=1, width=2)
    d.ellipse([int(s * 0.44), int(s * 0.56), int(s * 0.56), int(s * 0.68)], fill=1)
    d.line([(int(s * 0.50), int(s * 0.66)), (int(s * 0.50), int(s * 0.78))], fill=1, width=2)


def _draw_radar(d: ImageDraw.ImageDraw, s: int) -> None:
    cx, cy = int(s * 0.50), int(s * 0.82)
    for frac in (0.28, 0.50, 0.72):
        r = int(s * frac)
        d.arc([cx - r, cy - r, cx + r, cy + r], 200, 340, fill=1, width=2)
    d.line([(cx, cy), (int(s * 0.76), int(s * 0.26))], fill=1, width=2)
    d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=1)


def _draw_scope(d: ImageDraw.ImageDraw, s: int) -> None:
    d.rectangle([int(s * 0.08), int(s * 0.14), int(s * 0.92), int(s * 0.86)], outline=1, width=2)
    pts = [
        (int(s * 0.14), int(s * 0.50)),
        (int(s * 0.30), int(s * 0.26)),
        (int(s * 0.50), int(s * 0.74)),
        (int(s * 0.70), int(s * 0.26)),
        (int(s * 0.86), int(s * 0.50)),
    ]
    d.line(pts, fill=1, width=2)


def _draw_battery(d: ImageDraw.ImageDraw, s: int) -> None:
    d.rectangle([int(s * 0.12), int(s * 0.28), int(s * 0.82), int(s * 0.74)], outline=1, width=2)
    d.rectangle([int(s * 0.82), int(s * 0.42), int(s * 0.90), int(s * 0.60)], fill=1)
    d.rectangle([int(s * 0.20), int(s * 0.36), int(s * 0.36), int(s * 0.66)], fill=1)
    d.rectangle([int(s * 0.42), int(s * 0.36), int(s * 0.58), int(s * 0.66)], fill=1)


def _draw_badge(d: ImageDraw.ImageDraw, s: int) -> None:
    cx, cy = s // 2, s // 2
    r = int(s * 0.40)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=1, width=2)
    d.line([(int(s * 0.30), int(s * 0.68)), (int(s * 0.30), int(s * 0.32))], fill=1, width=2)
    d.line([(int(s * 0.30), int(s * 0.32)), (int(s * 0.70), int(s * 0.68))], fill=1, width=2)
    d.line([(int(s * 0.70), int(s * 0.68)), (int(s * 0.70), int(s * 0.32))], fill=1, width=2)


def _draw_njupt(d: ImageDraw.ImageDraw, s: int) -> None:
    logo_path = Path(__file__).resolve().parents[1] / "knowledge" / "assets" / "njupt_logo.png"
    if logo_path.exists():
        raw = Image.open(logo_path).convert("L")
        scale = min(s / raw.width, s / raw.height)
        nw = max(1, int(round(raw.width * scale)))
        nh = max(1, int(round(raw.height * scale)))
        resized = raw.resize((nw, nh), Image.Resampling.LANCZOS)
        ox = (s - nw) // 2
        oy = (s - nh) // 2
        px = resized.load()
        for y in range(nh):
            for x in range(nw):
                if px[x, y] < 160:
                    d.point((ox + x, oy + y), fill=1)
        return
    _draw_badge(d, s)


ICONS = {
    "tower": _draw_tower,
    "note": _draw_note,
    "shield": _draw_shield,
    "lock": _draw_lock,
    "radar": _draw_radar,
    "scope": _draw_scope,
    "battery": _draw_battery,
    "badge": _draw_badge,
    "njupt": _draw_njupt,
}


def render_icon(icon_name: str, size: int) -> Image.Image:
    if icon_name not in ICONS:
        raise ValueError(f"Unknown icon: {icon_name}")
    if size not in (24, 32):
        raise ValueError("Size must be 24 or 32")
    img = Image.new("1", (size, size), 0)
    draw = ImageDraw.Draw(img)
    ICONS[icon_name](draw, size)
    return img


def to_c_header(img: Image.Image, sym: str) -> str:
    w, h = img.size
    bpr = (w + 7) // 8
    raw = []
    px = img.load()
    for y in range(h):
        for bx in range(bpr):
            val = 0
            for bit in range(8):
                x = bx * 8 + bit
                if x < w and px[x, y]:
                    val |= 1 << (7 - bit)
            raw.append(f"0x{val:02X}U")
    lines = [
        f"/* OledUi_DrawBitmap(0U, 0U, {w}U, {h}U, {sym}); */",
        f"static const uint8_t {sym}[{len(raw)}] = {{",
    ]
    for i in range(0, len(raw), 12):
        lines.append("    " + ", ".join(raw[i : i + 12]) + ",")
    lines.append("};")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="离线矢量 OLED 单色图标生成器 (24x24 / 32x32)")
    parser.add_argument("--list", action="store_true", help="列出全部内置图标")
    parser.add_argument("--icon", default="badge", help="图标名称")
    parser.add_argument("--size", type=int, default=24, choices=(24, 32), help="尺寸 24 或 32")
    parser.add_argument("--name", default="g_icon_bmp", help="C 数组符号名")
    parser.add_argument("--out", default="", help="输出 .h 文件路径")
    parser.add_argument("--preview", default="", help="可选输出放大预览 PNG 路径")
    args = parser.parse_args()

    if args.list:
        print("Available icons:", ", ".join(sorted(ICONS)))
        return 0

    img = render_icon(args.icon, args.size)
    code = to_c_header(img, args.name)
    if args.out:
        out_p = Path(args.out)
        try:
            write_text_atomic(out_p, code)
        except OSError as error:
            print(f"无法写入图标头文件：{error}", file=sys.stderr)
            return 2
        print(f"Generated: {args.out}")
    else:
        print(code)
    if args.preview:
        img.convert("L").resize((args.size * 4, args.size * 4), Image.NEAREST).save(args.preview)
    return 0


if __name__ == "__main__":
    sys.exit(main())
