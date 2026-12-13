import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import oled_preview as op  # noqa: E402


class OledToolsTests(unittest.TestCase):
    def test_clear_after_drawing(self):
        box = dict(x=0, y=16, w=128, h=48)
        wave = dict(type="wave", **box)
        grid = dict(type="grid", **box)
        clear = dict(type="clear_rect", **box)
        rect = dict(type="rect", **box)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"layout.json"
            for items, expected in [
                ([grid,wave],0), ([rect,dict(type="vline",x=0,y=16,len=48)],0),
                ([clear,wave],0), ([grid,wave,clear],1), ([rect,clear],1),
                ([dict(type="progress",pct=70,**box),clear],1),
                ([rect,dict(type="clear_rect",x=5,y=20,w=8,h=8)],0),
            ]:
                path.write_text(json.dumps({"items":items}),encoding="utf-8")
                res = subprocess.run([sys.executable,"-X","utf8",str(ROOT/"tools/oled_preview.py"),
                                      str(path),"--strict"], capture_output=True,text=True,encoding="utf-8")
                self.assertEqual(res.returncode,expected,res.stdout+res.stderr)
                if expected:
                    self.assertIn("clear_rect",res.stdout)

    def test_faint_glyph_retry_and_blank_rejection(self):
        import gen_oled_font as font
        from PIL import Image
        from unittest.mock import patch
        face = font.load_font(10)
        original = font.ImageDraw.ImageDraw.text

        def faint(draw, xy, text, **kw):
            kw["fill"] = 40
            original(draw, xy, text, **kw)

        with patch.object(font.ImageDraw.ImageDraw, "text", faint):
            self.assertTrue(any(font.render_char_nxn("°", face, 10)))
            self.assertTrue(any(font.render_char_16x16("Ω", face)))
            w, h, data = font.render_text_strip("小 μ", face, 10)
            self.assertEqual((w, h), (30, 10))
            self.assertTrue(any(data[::4]))
            self.assertTrue(any(data[3::4]))
        with self.assertRaises(ValueError):
            font.render_char_nxn(" ", face, 10)
        with self.assertRaises(ValueError):
            font.render_text_strip(" ", face, 10)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "gray.png"
            Image.new("L", (8, 8), 0).save(path)
            with self.assertRaises(ValueError):
                font.render_image_bitmap(path, 8, 8)
            Image.new("L", (8, 8), 20).save(path)
            self.assertTrue(any(font.render_image_bitmap(path, 8, 8)))

    def test_gen_oled_font_modes_and_sizes(self):
        gen_py = ROOT / "tools" / "gen_oled_font.py"
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out16 = td_p / "f16.h"
            r1 = subprocess.run([sys.executable, "-X", "utf8", str(gen_py), "电赛", "--out", str(out16)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("uint16_t CustomGlyphs[2][16]", out16.read_text(encoding="utf-8"))

            out24 = td_p / "f24.h"
            r2 = subprocess.run([sys.executable, "-X", "utf8", str(gen_py), "电赛", "--size", "24", "--font", "simhei", "--out", str(out24)], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            txt24 = out24.read_text(encoding="utf-8")
            self.assertIn("CUSTOMGLYPHS_SIZE 24U", txt24)
            self.assertIn("uint8_t CustomGlyphs[2][72]", txt24)

            out_strip = td_p / "strip.h"
            r3 = subprocess.run([sys.executable, "-X", "utf8", str(gen_py), "电赛", "--size", "12", "--mode", "strip", "--out", str(out_strip)], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            txt_s = out_strip.read_text(encoding="utf-8")
            self.assertIn("CUSTOMGLYPHS_W 24U", txt_s)
            self.assertIn("CUSTOMGLYPHS_H 12U", txt_s)

    def test_blueprints_zero_errors(self):
        data = json.loads((ROOT / "examples" / "oled_blueprints.json").read_text(encoding="utf-8"))
        for page in data["pages"]:
            _, rep = op.render_page(page, scale=2)
            self.assertEqual(rep["errors"], [], f"{page['name']} errors: {rep['errors']}")
            self.assertEqual(rep["warnings"], [], f"{page['name']} warnings: {rep['warnings']}")

    def test_strict_live_counter_overlap(self):
        items = [{"type": "small_str", "x": 70, "y": 51, "text": "+5.0cm"},
                 {"type": "small_row", "row": 7, "text": "TIMER 00:00"}]
        with tempfile.TemporaryDirectory() as temp:
            layout = Path(temp) / "layout.json"
            for y, expected in ((51, 1), (48, 0)):
                items[0]["y"] = y
                layout.write_text(json.dumps({"items": items}), encoding="utf8")
                result = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools/oled_preview.py"),
                                         str(layout), "--strict"], capture_output=True, text=True, encoding="utf8")
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected:
                    self.assertIn("ERROR: 元素重叠", result.stdout)
                    self.assertIn("small_row@7", result.stdout)

    def test_text_geometry_and_strokes(self):
        def errors(*items):
            return op.render_page({"items": list(items)}, scale=1)[1]["errors"]
        for kind in ("row", "small_row", "row_invert", "small_row_invert", "split_row", "split_small_row"):
            row = dict(type=kind, row=0, left="A") if "split" in kind else dict(type=kind, row=0, text="A")
            for other in ("zh", "zh16", "str", "small_str", "big_str", "str_align", "small_str_align", "big_str_align"):
                obj = dict(type=other, x=96, y=7, align="right", text="X")
                self.assertIn("元素重叠", str(errors(row, obj)), (kind, other))
        text = dict(type="small_str", x=32, y=16, text="X")
        for graphic in (dict(type="rect", x=32, y=10, w=20, h=20),
                        dict(type="line", x0=5, y0=16, x1=40, y1=16),
                        dict(type="vline", x=37, y=23, len=10),
                        dict(type="progress", x=37, y=23, w=60, h=6, pct=0),
                        dict(type="circle", cx=40, cy=16, r=8),
                        dict(type="arc", cx=40, cy=16, r=8)):
            for pair in ((graphic, text), (text, graphic)):
                self.assertIn("元素重叠", str(errors(*pair)), pair)
        self.assertTrue(errors(dict(type="small_row_invert", row=7, text="X"),
                               dict(type="hline", x=127, y=63, len=1)))
        frame = dict(type="rect", x=20, y=10, w=40, h=20)
        self.assertFalse(errors(frame, text, dict(type="vline", x=38, y=8, len=30)))
        self.assertFalse(errors(dict(type="rect", x=0, y=0, w=128, h=16, filled=1),
                                dict(type="zh16", x=0, y=0, text="电", invert=1)))

    def test_graphic_clipping(self):
        for item in (dict(type="circle", cx=123, cy=30, r=5), dict(type="circle", cx=4, cy=60, r=4),
                     dict(type="line", x0=5, y0=63, x1=5, y1=64, dotted=1),
                     dict(type="arc", cx=120, cy=32, r=8), dict(type="small_str", x=123, y=56, text="A"),
                     dict(type="str_align", align="center", y=49, text="A"),
                     dict(type="big_str", x=112, y=33, text="A"), dict(type="zh", size=12, x=117, y=0, text="电")):
            self.assertTrue(op.render_page({"items": [item]}, scale=1)[1]["errors"], item)

    def test_preview_detects_collision_and_invert_zh(self):
        bad_page = {
            "name": "bad",
            "items": [
                {"type": "row_invert", "row": 0, "text": "TOP"},
                {"type": "zh16", "x": 80, "y": 0, "text": "电", "invert": 0},
                {"type": "row", "row": 0, "text": "12345678901234567"},
            ],
        }
        _, rep = op.render_page(bad_page, scale=2)
        self.assertTrue(any("元素重叠" in e for e in rep["errors"]))
        self.assertTrue(any("> 16" in e for e in rep["errors"]))
        self.assertTrue(any("隐身" in w for w in rep["warnings"]))

    def test_audit_oled_source_catches_triangle_overflow(self):
        src = '''
        const char *wave = "UNKNOWN";
        if (t) wave = "TRIANGLE";
        OledUi_DrawRowInvert(0U, "-%02u- %s %uHz", sec, wave, hz);
        '''
        rep = op.audit_oled_source(src)
        self.assertTrue(any(e["code"] == "HW_OLED_TEXT_OVERFLOW" for e in rep["errors"]))

    def test_audit_warns_splitrow_scrollbar_and_invert_bg(self):
        src = '''
        OledUi_DrawSplitRow(1U, 1U, "A", "B");
        OledUi_DrawScrollBar(125U, 8U, 48U, 0U, 3U, 5U);
        OledUi_DrawGlyphs16x16Ex(0U, 16U, CustomGlyphs, 2U, 1U);
        '''
        rep = op.audit_oled_source(src)
        codes = {w["code"] for w in rep["warnings"]}
        self.assertIn("HW_OLED_SPLITROW_SCROLLBAR", codes)

        src2 = 'OledUi_DrawGlyphs16x16Ex(0U, 0U, CustomGlyphs, 2U, 1U);'
        rep2 = op.audit_oled_source(src2)
        self.assertIn("HW_OLED_INVERT_ZH_BG", {w["code"] for w in rep2["warnings"]})

    def test_split_bar_scroll_bar_render(self):
        page = {
            "name": "sb",
            "items": [
                {"type": "split_bar", "x": 0, "y": 8, "w": 123, "invert": 1, "left": "A", "right": "1"},
                {"type": "scroll_bar", "x": 125, "y": 8, "h": 48, "top": 1, "visible": 3, "total": 5},
            ],
        }
        _, rep = op.render_page(page, scale=2)
        self.assertEqual(rep["errors"], [])

    def test_rect_filled_detects_transparent_zh(self):
        p_bad = {
            "name": "r1",
            "items": [
                {"type": "rect", "x": 0, "y": 0, "w": 128, "h": 16, "filled": 1},
                {"type": "zh16", "x": 0, "y": 0, "text": "电", "invert": 0},
            ],
        }
        _, rep_bad = op.render_page(p_bad, scale=2)
        self.assertTrue(any("隐身" in w for w in rep_bad["warnings"]))

        p_ok = {
            "name": "r2",
            "items": [
                {"type": "rect", "x": 0, "y": 0, "w": 128, "h": 16, "filled": 1},
                {"type": "zh16", "x": 0, "y": 0, "text": "电", "invert": 1},
            ],
        }
        _, rep_ok = op.render_page(p_ok, scale=2)
        self.assertEqual(rep_ok["warnings"], [])

    def test_splitrow_scrollbar_scoped_and_row0_ok(self):
        src_cross_func = '''
        static void DrawT2(void) {
            OledUi_DrawScrollBar(125U, 8U, 48U, 0U, 3U, 5U);
        }
        static void DrawT3(void) {
            OledUi_DrawSplitRow(0U, 1U, "T3 RUN", "1500Hz");
        }
        '''
        rep1 = op.audit_oled_source(src_cross_func)
        self.assertFalse(any(w["code"] == "HW_OLED_SPLITROW_SCROLLBAR" for w in rep1["warnings"]))

        src_row0_same = '''
        static void DrawMenu(void) {
            OledUi_DrawSplitRow(0U, 1U, "TOP", "1/5");
            OledUi_DrawScrollBar(125U, 8U, 48U, 0U, 3U, 5U);
        }
        '''
        rep2 = op.audit_oled_source(src_row0_same)
        self.assertFalse(any(w["code"] == "HW_OLED_SPLITROW_SCROLLBAR" for w in rep2["warnings"]))

        src_row1_same = '''
        static void DrawMenuBad(void) {
            OledUi_DrawSplitRow(1U, 1U, "A", "B");
            OledUi_DrawScrollBar(125U, 8U, 48U, 0U, 3U, 5U);
        }
        '''
        rep3 = op.audit_oled_source(src_row1_same)
        self.assertTrue(any(w["code"] == "HW_OLED_SPLITROW_SCROLLBAR" for w in rep3["warnings"]))

    def test_gen_oled_icon_all_presets(self):
        icon_py = ROOT / "tools" / "gen_oled_icon.py"
        for name in ("tower", "note", "shield", "lock", "radar", "scope", "battery", "badge"):
            for sz in ("24", "32"):
                r = subprocess.run(
                    [sys.executable, "-X", "utf8", str(icon_py), "--icon", name, "--size", sz, "--name", f"g_{name}_{sz}"],
                    capture_output=True, text=True,
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(f"static const uint8_t g_{name}_{sz}[", r.stdout)

    def test_e_round_preview_strict_and_time_fmt(self):
        prev_py = ROOT / "tools" / "oled_preview.py"
        r_help = subprocess.run([sys.executable, "-X", "utf8", str(prev_py), "--help"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r_help.returncode, 0)
        for kw in ("small_str", "split_row", "arc", "icon"):
            self.assertIn(kw, r_help.stdout)

        p_ok = {
            "name": "arc_icon_ok",
            "items": [
                {"type": "icon", "x": 0, "y": 16, "icon": "radar", "size": 32},
                {"type": "arc", "cx": 64, "cy": 48, "r": 20, "start_deg": 15, "end_deg": 165, "dotted": 1},
            ],
        }
        img_ok, rep_ok = op.render_page(p_ok, scale=1)
        self.assertEqual(rep_ok["errors"], [])
        self.assertEqual(rep_ok["warnings"], [])
        self.assertIsNotNone(img_ok.getbbox())

        p_bad = {
            "name": "bad_schema_and_overlap",
            "items": [
                {"type": "small", "x": 0, "y": 0, "text": "X"},
                {"type": "split_row", "row": 0, "l": "A", "r": "B"},
                {"type": "small_str", "x": 100, "y": 56, "text": "15"},
                {"type": "zh16", "x": 96, "y": 48, "text": "接近"},
            ],
        }
        _, rep_bad = op.render_page(p_bad, scale=1)
        joined = "\n".join(rep_bad["errors"])
        self.assertIn("未知图元类型 'small'", joined)
        self.assertIn("缺少 'left'/'right'", joined)
        self.assertIn("元素重叠", joined)

        src_t = 'OledUi_DrawRow(0U, "CLK:%02u T=%u.%us", (unsigned)sec, (unsigned)(breath_period_ms / 1000U), (unsigned)(breath_period_ms % 1000U / 100U));\n'
        rep_t = op.audit_oled_source(src_t)
        self.assertEqual(rep_t["errors"], [])
        self.assertEqual(rep_t["warnings"], [])

        p_zh_ascii = {"name": "zh_ascii", "items": [{"type": "small_row", "row": 0, "text": "频率"}]}
        _, rep_za = op.render_page(p_zh_ascii, scale=1)
        self.assertTrue(any("非ASCII中文" in e for e in rep_za["errors"]))

        p_split_ov = {"name": "split_ov", "items": [{"type": "split_small_row", "row": 0, "left": "123456789012", "right": "123456789012"}]}
        _, rep_so = op.render_page(p_split_ov, scale=1)
        self.assertTrue(any("超 21 列" in e for e in rep_so["errors"]))

    def test_source_format_operands_and_geometry(self):
        source = r"""
static const char fmt[] = "X:%.*s";
OledUi_DrawRow(0U, fmt, 4, "A longer literal");
OledUi_DrawRow(1U, "%u %s", 2U);
OledUi_DrawRow(0x4U, "X");
#if 0
OledUi_DrawRow(7U, msg);
#endif
"""
        self.assertEqual(
            [issue["code"] for issue in op.audit_oled_source(source)["errors"]],
            ["HW_OLED_FORMAT_ARGS", "HW_OLED_ROW_RANGE"],
        )
        _, report = op.render_page({"items": [
            {"type": "hline", "x": "bad", "y": 3, "len": 8},
            {"type": "split_bar", "x": 0, "y": 16, "w": 40, "left": "LONG", "right": "ROW"},
            {"type": "wave", "x": 0, "y": 32, "w": 128, "h": 32, "y_max": 0},
        ]}, scale=1)
        self.assertEqual(len(report["errors"]), 3)
        self.assertIn("超 5 列", report["errors"][1])
        self.assertNotEqual(op._sample_wave("saw_up"), op._sample_wave("saw_down"))

    def test_plan_fonts_dedup_stable_and_valid(self):
        with tempfile.TemporaryDirectory(prefix="考场 字模-") as temp:
            base = Path(temp)
            src, out = base / "布局.json", base / "User" / "PlanFonts.h"
            a = {"items": [{"type": "zh16", "text": "电赛"}, {"type": "zh16", "x": 48, "text": "同步"}]}
            b = {"items": [{"type": "zh16", "text": "同步"}]}
            cmd = [sys.executable, "-X", "utf8", str(ROOT / "tools" / "oled_preview.py"),
                   str(src), "--emit-font", str(out), "--strict", "--json"]
            src.write_text(json.dumps({"pages": [a, b]}, ensure_ascii=False), encoding="utf-8")
            r = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            names = json.loads(r.stdout)["fonts"]
            self.assertEqual(set(names), {"电赛", "同步"})
            header = out.read_text(encoding="utf-8")
            self.assertEqual(header.count("static const uint16_t"), 2)
            self.assertIn(f"{names['电赛'].upper()}_COUNT 2U", header)
            self.assertIn(f"电赛 -> {names['电赛']}", header)
            src.write_text(json.dumps({"pages": [b, a]}), encoding="utf-8")
            reorder = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(json.loads(reorder.stdout)["fonts"], names)
            before = out.read_bytes()
            src.write_text(json.dumps({"pages": [{"items": [{"type": "zh16", "text": "超宽"*9}]}]}), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            self.assertEqual(out.read_bytes(), before)
            denied = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools" / "gen_oled_font.py"),
                                     "加字", "--out", str(out)], capture_output=True)
            self.assertEqual(denied.returncode, 2)
            self.assertEqual(out.read_bytes(), before)

    def test_extension_header_lock_keeps_existing_arrays(self):
        from file_io import generated_file_lock

        with tempfile.TemporaryDirectory(prefix="追加 字模-") as temp:
            target = Path(temp) / "临时字.h"
            tool = [sys.executable, "-X", "utf8", str(ROOT / "tools" / "gen_oled_font.py")]
            def run(text, name):
                return subprocess.run(tool + [text, "--out", str(target), "--name", name, "--append"],
                                      capture_output=True, encoding="utf-8")
            first = run("第一", "ExtraFirst")
            self.assertEqual(first.returncode, 0, first.stderr)
            original = target.read_bytes()
            with generated_file_lock(target):
                self.assertEqual(run("第二", "ExtraSecond").returncode, 2)
                self.assertEqual(target.read_bytes(), original)
            second = run("第二", "ExtraSecond")
            self.assertEqual(second.returncode, 0, second.stderr)
            combined = target.read_bytes()
            self.assertTrue(combined.startswith(original))
            self.assertIn(b"EXTRASECOND_COUNT 2U", combined)
            self.assertEqual(run("覆盖", "ExtraFirst").returncode, 2)
            self.assertEqual(target.read_bytes(), combined)
            self.assertEqual(list(target.parent.glob(f".{target.name}-*")), [])

    def test_non_ascii_points_to_generated_font(self):
        source = 'OledUi_DrawRow(0U,"中文"); OledUi_DrawSmallStr(0U, 8U, "中文", 0U);'
        errors = op.audit_oled_source(source)["errors"]
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(e["code"] == "HW_OLED_NON_ASCII" and
                            e["msg"].endswith("（中文请用 PlanFonts.h 或 gen_oled_font.py + OledUi_DrawGlyphs16x16）")
                            for e in errors))

    def test_oled_preview_presets_cli(self):
        prev_py = ROOT / "tools" / "oled_preview.py"
        r_list = subprocess.run(
            [sys.executable, "-X", "utf8", str(prev_py), "--list-presets"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(r_list.returncode, 0, r_list.stderr)
        self.assertIn("L9_SCOPE_ZH_PERSIST", r_list.stdout)
        self.assertIn("L10_CONTEST_HOME", r_list.stdout)

        r_pre = subprocess.run(
            [sys.executable, "-X", "utf8", str(prev_py), "--preset", "L9"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(r_pre.returncode, 0, r_pre.stderr)
        data = json.loads(r_pre.stdout)
        self.assertEqual(data["pages"][0]["name"], "L9_SCOPE_ZH_PERSIST")
        _, rep = op.render_page(data["pages"][0], scale=1)
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["warnings"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
