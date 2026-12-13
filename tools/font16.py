import argparse
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def render(text, font_path):
    font = ImageFont.truetype(str(font_path), size=16)
    found = []
    for char in text:
        left, top, right, bottom = font.getbbox(char)
        if right <= left or bottom <= top:
            raise ValueError("Use visible characters")
        source = Image.new("L", (right - left, bottom - top))
        ImageDraw.Draw(source).text((-left, -top), char, font=font, fill=255)
        source.thumbnail((16, 16))
        cell = Image.new("L", (16, 16))
        cell.paste(source, ((16 - source.width)//2, (16 - source.height)//2))
        found.append([sum((cell.getpixel((x, y)) >= 95) << (15 - x) for x in range(16))
                      for y in range(16)])
    contents = ["#ifndef TITLE_FONT_H", "#define TITLE_FONT_H", "#include <stdint.h>",
                f"#define TITLE_GLYPH_COUNT {len(found)}U",
                "static const uint16_t TitleGlyphs[TITLE_GLYPH_COUNT][16] = {"]
    contents += ["    {" + ", ".join(f"0x{value:04X}" for value in rows) + "}," for rows in found]
    return "\n".join([*contents, "};", "#endif", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a small 16x16 OLED title bitmap from a font installed locally.")
    parser.add_argument("text")
    parser.add_argument("header", type=Path)
    parser.add_argument("--font", type=Path, default=Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc")
    arguments = parser.parse_args()
    if not 1 <= len(arguments.text) <= 8:
        parser.error("A 128px row holds 1–8 glyphs")
    arguments.header.write_text(render(arguments.text, arguments.font), encoding="ascii")
