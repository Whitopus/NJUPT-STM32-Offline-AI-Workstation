"""Read project-local C inputs without following includes into System/Hardware."""
import re
from bisect import bisect_right
from pathlib import Path

from c_source import active_c, int_literal, iter_calls, mask_c, object_macros, resolve_token, split_args
from file_io import decode_text


def user_sources(main: Path) -> str:
    root = main.parent.resolve()
    if root.name.lower() != "user":
        return decode_text(main.read_bytes())
    files = [main.resolve()] + sorted(p for p in root.rglob("*") if p.suffix.lower() == ".c"
                                    and p.name.lower() != "stm32f10x_it.c" and p != main.resolve()
                                    and p.resolve().is_relative_to(root))
    units = []
    emitted = set()
    for file in files:
        seen = set()
        headers = []

        def visit(path):
            seen.add(path)
            text = decode_text(path.read_bytes())
            if path != file:
                # A normal include guard is true on first inclusion.
                guard = re.match(r"\s*#\s*ifndef\s+(\w+)\s*#\s*define\s+\1\b", mask_c(text))
                if guard:
                    text = re.sub(r"(?m)^([ \t]*#\s*)ifndef\s+" + guard[1] + r"\b", r"\g<1>if 1", text, count=1)
            # Prototypes in headers and local forward declarations aren't calls.
            text = re.sub(r"(?m)^[ \t]*(?:(?:extern|static)\s+)?(?:void|u?int\d+_t|int)\s+\w+\s*\([^;{}]*\)\s*;",
                          lambda m: "\n" * m[0].count("\n"), text)
            for inc in re.findall(r'(?m)^[ \t]*#\s*include\s*["<]([^">\n]+\.h)[">]', active_c(text), re.I):
                for folder in (path.parent, root):
                    hp = (folder / inc).resolve()
                    if hp.is_relative_to(root) and hp.is_file():
                        if hp not in seen:
                            headers.append((hp, visit(hp)))
                        break
            return text

        body = visit(file)
        parts = [body]
        for hp, content in headers:
            if hp not in emitted:
                parts.append(content)
                emitted.add(hp)
            else:
                parts.append("\n".join(re.findall(r"(?m)^[ \t]*#\s*define\b.*", active_c(content))))
        units.append("\n".join(parts))
    # Local aliases may have different meanings in two .c files.
    defs = [object_macros(active_c(u)) for u in units]
    common = object_macros(active_c("\n".join(units)))
    for i, unit in enumerate(units):
        local = defs[i].keys() - common.keys()
        if local:
            pattern = r"\b(?:" + "|".join(map(re.escape, local)) + r")\b"
            visible = mask_c(unit, literals=True)
            units[i] = re.sub(pattern, lambda m: f"UNIT{i}_{m[0]}" if visible[m.start()].strip() else m[0], unit)
    return "\n".join(units)


def legacy_bench(main: Path) -> frozenset[str]:
    """Only older STEP_PACKET projects have a separate BENCH board pin table."""
    root = main.parent.parent
    bench = root / "BENCH.md"
    if any((root / name).exists() for name in ("ARCH.md", "TASK_SPEC.md")) or not (
            (root / "STEP_PACKET.md").is_file() and bench.is_file()):
        return frozenset()
    table = "\n".join(line.split("|")[2] for line in decode_text(bench.read_bytes()).splitlines()
                      if line.startswith("|") and line.count("|") >= 3)
    return frozenset(re.findall(r"\b(?:PB[567]|TIM4(?=_CH[12]))(?!\d)", table))


TIM_PINS = {"TIM1": ("PA8", "PA9", "PA10", "PA11"), "TIM2": ("PA0", "PA1", "PA2", "PA3"),
            "TIM3": ("PA6", "PA7", "PB0", "PB1"), "TIM4": ("PB6", "PB7", "PB8", "PB9")}


def _bits(expr, defs, seen=()):
    expr = resolve_token(expr.strip(), {})
    if "|" in expr:
        for part in expr.split("|"):
            yield from _bits(part, defs, seen)
    elif expr in defs and expr not in seen and len(seen) < 16:
        yield from _bits(defs[expr], defs, seen + (expr,))
    else:
        yield expr


def raw_spl(code, defs, add_pin, add_timer, items, confirmations):
    """Decode SPL init structures at the call, keeping kit and raw claims separate."""
    masks = {"GPIO_Pin_All": "0xFFFF", **defs}
    for key, val in re.findall(r"(?m)^[ \t]*#\s*define\s+(\w+)[ \t]+(.+)$", code.replace("\\\n", " ")):
        if "|" in val or "<<" in val:
            masks[key] = val
    code = re.sub(r"(?m)^[ \t]*#.*", "", code.replace("\\\n", " "))
    clocks, required, remap = set(), set(), set()
    gpios, channels = [], {}
    bases, claimed = set(), set()
    # Only a function boundary resets the tracked structure, not an inner if/for.
    boundaries = [0]
    depth = 0
    for brace in re.finditer(r"[{}]", code):
        if brace[0] == "{":
            depth += 1
        else:
            depth -= 1
            if depth == 0 and not re.compile(r"\s*;").match(code, brace.end()):
                boundaries.append(brace.end())
    for name, _, args in iter_calls(code, "RCC_APB2PeriphClockCmd|GPIO_PinRemapConfig"):
        if len(args) != 2 or resolve_token(args[1], defs) not in ("ENABLE", "1", "1U"):
            continue
        for part in _bits(args[0], masks):
            if name == "GPIO_PinRemapConfig":
                remap.update(re.findall(r"TIM[1-4]", part))
            elif re.fullmatch(r"RCC_APB2Periph_GPIO[A-G]", part):
                clocks.add(part[-5:])
    for assignment in re.findall(r"\bRCC\s*->\s*APB2ENR\s*\|?=([^;]+);", code):
        for part in _bits(assignment, masks):
            if re.fullmatch(r"RCC_APB2ENR_IOP[A-G]EN", part):
                clocks.add("GPIO" + part[-3])

    names = "GPIO_Init|TIM_(?:TimeBaseInit|ICInit|PWMIConfig|OC[1-4]Init|EncoderInterfaceConfig)|DMA_Init"
    for name, at, args in iter_calls(code, names):
        if len(args) < 2:
            continue
        target = resolve_token(args[0], defs)
        if name == "DMA_Init":
            if target == "DMA1_Channel3":
                add_pin("DMA1_CH3", "SPL DMA_Init")
            continue
        var = re.escape(resolve_token(args[1].lstrip("& "), defs))
        scope = code[boundaries[bisect_right(boundaries, at) - 1]:at]

        def field(key, index=0):
            matches = re.findall(rf"\b{var}\s*(?:\.|->)\s*{key}\s*=\s*([^;]+);", scope)
            if matches:
                return resolve_token(matches[-1], defs)
            init = re.findall(rf"\b{var}\s*=\s*\{{([^}}]+)\}}", scope)
            values = split_args(init[-1]) if init else []
            return resolve_token(values[index], defs) if index < len(values) else ""

        if name == "GPIO_Init":
            if not re.fullmatch("GPIO[A-G]", target):
                confirmations.append(f"SPL GPIO_Init 端口待确认：{target}")
                continue
            required.add(target)
            mode = field("GPIO_Mode", 2)
            for part in _bits(field("GPIO_Pin"), masks):
                m = re.fullmatch(r"GPIO_Pin_(1[0-5]|\d)|1[UuLl]*\s*<<\s*(1[0-5]|\d)[UuLl]*", part)
                value = (1 << int(m[1] or m[2])) if m else int_literal(part)
                if not value or not 0 < value < 65536:
                    confirmations.append(f"SPL {target} 引脚待确认：{part or args[1]}")
                    continue
                for i in range(16):
                    if value & (1 << i):
                        gpios.append((f"P{target[-1]}{i}", mode))
            continue
        if target not in TIM_PINS:
            confirmations.append(f"SPL {name} 定时器待确认：{target}")
            continue
        add_timer(target, "SPL " + target)
        if name == "TIM_TimeBaseInit":
            if target in bases:
                add_timer(target, "SPL 重复时基初始化")
            bases.add(target)
            items.append({"device": "SPL " + target, "pins": {}, "guide": "内部时基，核对 PSC/ARR。"})
            continue
        output = name.startswith("TIM_OC")
        if output:
            nums = [int(name[6])]
            resources = nums
        elif name == "TIM_EncoderInterfaceConfig":
            nums = [1, 2]
            resources = nums
        else:
            m = re.fullmatch(r"TIM_Channel_([1-4])", field("TIM_Channel"))
            if not m:
                confirmations.append(f"SPL {target} 输入捕获通道待确认")
                continue
            n = int(m[1])
            resources = [1, 2] if name == "TIM_PWMIConfig" else [n]
            if field("TIM_ICSelection", 2) == "TIM_ICSelection_IndirectTI":
                n = ((n - 1) ^ 1) + 1
            nums = [n]
        for channel in resources:
            if (target, channel) in claimed:
                add_timer(target, f"SPL CH{channel} 重复配置")
            claimed.add((target, channel))
        if output and field("TIM_OutputState", 1) == "TIM_OutputState_Disable":
            items.append({"device": "SPL " + target, "pins": {}, "guide": "输出比较未启用引脚。"})
            continue
        for n in nums:
            label = f"{target}_CH{n}"
            if target in remap:
                confirmations.append(f"SPL {label} 已重映射，核实实物引脚")
                continue
            pin = TIM_PINS[target][n-1]
            role = "输出" if output else "输入"
            owner = f"SPL {label} {role}"
            if pin in channels and not (output or channels[pin]):
                continue
            if pin in channels:
                add_pin(pin, "SPL 同通道重复配置")
            channels[pin] = output
            add_pin(pin, owner)
            items.append({"device": owner, "pins": {role: pin, "地": "GND"},
                          "guide": "接示波器探头，共地。" if output else "接信号发生器 HighZ 0~3.3V，共地。"})
    seen = set()
    for pin, mode in gpios:
        if pin in channels and pin not in seen and (
                not mode or (channels[pin] and "AF_" in mode) or
                (not channels[pin] and mode in ("GPIO_Mode_IN_FLOATING", "GPIO_Mode_IPD", "GPIO_Mode_IPU"))):
            seen.add(pin)
            continue
        owner = "SPL GPIO " + (mode or "模式待确认")
        add_pin(pin, owner if pin not in seen else owner + " 重复配置")
        seen.add(pin)
        items.append({"device": owner, "pins": {"信号": pin, "地": "GND"},
                      "guide": "输出接示波器，输入限 0~3.3V，确认方向后共地。"})
    return sorted(required - clocks)
