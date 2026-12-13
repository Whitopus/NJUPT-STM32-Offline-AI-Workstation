import argparse
import re
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from c_source import active_c, mask_c

WS_ROOT = Path(__file__).resolve().parents[1]
KIT_DIR = WS_ROOT / "modules" / "contest-kit"
TPL_SYS_DIR = WS_ROOT / "templates" / "f103c8-spl" / "System"
TPL_HW_DIR = WS_ROOT / "templates" / "f103c8-spl" / "Hardware"

ALIASES = {
    "adc": "AdcSimple",
    "oled": "OledUi",
    "cmd": "CmdParser",
    "pwm": "PwmOut",
    "us": "Ultrasonic",
    "freq": "FreqCap",
    "dual": "DualCap",
    "pulse": "PulseGen",
    "enc": "Encoder",
    "dht": "Dht11",
    "flash": "FlashStore",
    "rgb": "RgbLed",
    "buzz": "Buzzer",
    "km": "KeyMatrix",
    "ser": "SerialFmt",
    "task": "TaskFrame",
    "timer": "SoftTimer",
    "diag": "SysDiag",
    "u2": "Uart2",
    "math": "MathKit",
    "pid": "MathKit",
    "filter": "MathKit",
    "cap": "Capture",
    "sync": "PhaseSync",
    "wave": "WaveGen",
    "dac": "WaveGen",
    "wg": "WaveGen",
    "serial": "Serial",
    "uart": "Serial",
    "tick": "Tick",
    "delay": "Delay",
    "oled_hw": "OLED",
    "gfx": "OLED_GFX",
}


def available_modules(*, library_only: bool = False) -> dict[str, tuple[str, Path]]:
    """扫描模板基础驱动与 contest-kit 头文件，同名时以 contest-kit 为准。"""
    mods: dict[str, tuple[str, Path]] = {}
    if TPL_SYS_DIR.exists():
        for p in sorted(TPL_SYS_DIR.glob("*.h")):
            if p.stem.lower() == "capture":
                continue
            mods[p.stem.lower()] = (p.stem, p)
    if TPL_HW_DIR.exists():
        for p in sorted(TPL_HW_DIR.glob("*.h")):
            if p.stem.lower() == "oled_font":
                continue
            mods[p.stem.lower()] = (p.stem, p)
    for p in sorted(KIT_DIR.glob("*.h")):
        mods[p.stem.lower()] = (p.stem, p)
    if library_only:
        return mods
    for local_dir in (Path.cwd() / "System", Path.cwd() / "Hardware"):
        if local_dir.exists() and local_dir.resolve() not in (TPL_SYS_DIR.resolve(), TPL_HW_DIR.resolve()):
            for p in sorted(local_dir.glob("*.h")):
                if p.stem.lower() != "oled_font":
                    mods[p.stem.lower()] = (p.stem, p)
    return mods


def resolve_module(name: str, mods: dict[str, tuple[str, Path]]) -> tuple[str, Path] | None:
    key = name.strip().lower()
    if key.endswith(".h"):
        key = key[:-2]
    if key in ALIASES and ALIASES[key].lower() in mods:
        return mods[ALIASES[key].lower()]
    if key in mods:
        return mods[key]
    return None


def _short_fn_note(block: str) -> str:
    usage = re.search(r"@usage\s+([^\n]+)", block)
    if usage:
        return usage[1].strip(" */")
    for raw in block.splitlines():
        match = re.search(r"函\s*数\s*[:：]\s*(.+)", raw)
        if match:
            note = re.sub(r"\s+", " ", match[1]).strip(" */")
            return note if len(note) <= 22 else note[:21] + "…"
    return ""


def _compact_header_lines(lines: list[str]) -> str:
    """保留紧凑签名与按需使用说明。"""
    out: list[str] = []
    in_block = False
    block_buf: list[str] = []
    pending_note = ""
    struct_depth = 0
    decl_buf: list[str] = []
    declarations: set[str] = set()

    for line in lines:
        s = line.strip()
        if in_block:
            block_buf.append(line)
            if "*/" in s:
                in_block = False
                note = _short_fn_note("\n".join(block_buf))
                if note:
                    pending_note = note
                block_buf = []
            continue

        if s.startswith("/*"):
            if "*/" in s[2:]:
                note = _short_fn_note(s)
                if note:
                    pending_note = note
            else:
                in_block = True
                block_buf = [line]
            continue

        if not s or s.startswith("#include"):
            continue

        if s.startswith("#"):
            if "//" in line:
                line = line.split("//", 1)[0].rstrip()
            if line.strip():
                out.append(line.strip())
            pending_note = ""
            continue

        if "//" in line:
            line = line.split("//", 1)[0].rstrip()
            s = line.strip()
            if not s:
                continue

        if "{" in s:
            struct_depth += s.count("{") - s.count("}")
            out.append(line.rstrip())
            pending_note = ""
            continue
        if struct_depth > 0:
            struct_depth += s.count("{") - s.count("}")
            out.append(line.rstrip())
            continue

        decl_buf.append(s)
        if ";" in s:
            joined = re.sub(r"\s+", " ", " ".join(decl_buf)).strip()
            decl_buf = []
            if joined not in declarations:
                declarations.add(joined)
                out.append(f"{joined} /* {pending_note} */" if pending_note else joined)
            pending_note = ""

    if decl_buf:
        out.append(re.sub(r"\s+", " ", " ".join(decl_buf)).strip())
    return "\n".join(out).strip() + "\n"


def extract_clean_header(path: Path, compact: bool = True) -> str:
    source = path.read_text(encoding="utf-8-sig")
    code = mask_c(source)
    # Remove only the actual outer guard, leaving other macros and board declarations.
    guard = re.match(r"\s*#\s*ifndef[ \t]+(\w+)[ \t]*\n[ \t]*#\s*define[ \t]+\1[ \t]*(?:\n|$)", code)
    symbols = {"HOST_TEST": False}
    if guard:
        symbols[guard[1]] = False
    source = active_c(source, comments=True, symbols=symbols)
    if guard:
        source = re.sub(rf"(?m)^[ \t]*#\s*define[ \t]+{re.escape(guard[1])}[ \t]*$", "", source, count=1)
    if compact:
        return _compact_header_lines(source.splitlines())
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", source).strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="按需查询 STM32 板端原型。工程根目录优先读本工程 System/Hardware，未安装模块标工作站参考。")
    parser.add_argument("modules", nargs="*", help="模块名或短别名，如 adc oled cmd serial")
    parser.add_argument("--list", action="store_true", help="列出全部可用模块与短别名")
    parser.add_argument("--full", action="store_true", help="保留完整多行注释（默认紧凑单行签名）")
    parser.add_argument("--library", action="store_true", help="只查工作站积木和冻结母版的头文件")
    args = parser.parse_args()
    if args.list and (args.modules or args.full):
        parser.error("--list 不接受模块名或 --full")
    if args.full and not args.modules:
        parser.error("--full 至少需要一个模块")

    mods = available_modules(library_only=args.library)
    if args.list or not args.modules:
        rev: dict[str, list[str]] = {name: [] for name, _ in mods.values()}
        for al, target in ALIASES.items():
            if target in rev:
                rev[target].append(al)
        print("可用积木模块 (别名):")
        for mod in sorted(rev):
            als = ", ".join(rev[mod])
            print(f"  {mod:<12} ({als})" if als else f"  {mod}")
        return 0

    found_count = 0
    for raw in args.modules:
        resolved = resolve_module(raw, mods)
        if resolved is None:
            print(f"[WARN] 未知模块: {raw}。使用 --list 查看模块。", file=sys.stderr)
            continue
        mod, mod_path = resolved
        try:
            content = extract_clean_header(mod_path, compact=not args.full)
        except (OSError, UnicodeError) as error:
            print(f"[ERROR] {mod}.h: {error}", file=sys.stderr)
            continue
        print(f"=== {mod}.h ===")
        if (Path.cwd() / "Project.uvprojx").is_file() and mod_path.parent.resolve().parent != Path.cwd().resolve():
            print("/* 工作站参考；本工程未找到该头。 */")
        print(content, end="")
        found_count += 1
    return 0 if found_count > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
