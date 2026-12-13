import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from c_source import active_c, closing_delimiter, if_arms, function_spans, int_literal, iter_calls, iter_comments, mask_c, object_macros, resolve_token
from oled_preview import (_estimate_fmt_lengths, _iter_c_top_scopes, _parse_c_string_literal,
                          audit_oled_source, format_argument_count)
from wiring_guide import ADC1_DRIVER_CALLS, FT_ECHO_PINS, keymatrix_arrays, parse_wiring
from board_profile import load_board_profile
from new_delivery import check_flashstore_layout
from file_io import decode_text
from user_sources import user_sources, legacy_bench

FT_USABLE_PINS = {(f"GPIO{pin[1]}", int(pin[2:])) for pin in FT_ECHO_PINS}


def _parse_port_pin(port_expr: str, pin_expr: str, defs: dict[str, str]) -> tuple[str, int] | None:
    p = resolve_token(port_expr, defs)
    n = resolve_token(pin_expr, defs)
    mp = re.fullmatch(r"GPIO([A-G])", p)
    mn = re.fullmatch(r"GPIO_Pin_(\d+)", n)
    if mp and mn:
        return (f"GPIO{mp.group(1)}", int(mn.group(1)))
    return None

INIT_FUNCS_PINMAP = (
    "Key_InitChannel",
    "Buzzer_InitActiveLow",
    "Buzzer_InitPin",
    "Ultrasonic_Init",
    "Ultrasonic_InitCh",
    "AdcSimple_Init",
    "AdcSimple_AddChannel",
    "Dht11_Init",
    "Encoder_Init",
    "RgbLed_Init",
    "Motor_Init",
    "KeyMatrix_SetRowPin",
    "KeyMatrix_SetColPin",
)


def extract_func_body(src: str, func_name: str) -> str:
    spans = function_spans(mask_c(src, literals=True), func_name)
    return src[spans[0][0]:spans[0][1]] if len(spans) == 1 else ""


def audit_duplicate_pins(src: str) -> list[str]:
    clean = mask_c(active_c(src), literals=True)
    defs = object_macros(active_c(src, definite=True))
    fails = []
    seen: dict[str, str] = {}
    func_pattern = "|".join(re.escape(fn) for fn in INIT_FUNCS_PINMAP)

    if re.search(r"\bSysDiag_HeartbeatInit\s*\(", clean):
        seen["GPIOC.GPIO_Pin_13"] = "SysDiag_HeartbeatInit"

    for fn, _, parts in iter_calls(clean, func_pattern):
        for port, pin in zip(parts, parts[1:]):
            pair = _parse_port_pin(port, pin, defs)
            if pair is None:
                continue
            pin_key = f"{pair[0]}.GPIO_Pin_{pair[1]}"
            if pin_key in seen:
                fails.append(
                    f"FAIL HW_DUPLICATE_PIN: 引脚 {pin_key} 被 {seen[pin_key]}() 与 {fn}() 重复初始化，请核对引脚分配"
                )
            else:
                seen[pin_key] = fn

    for var_name, pins in keymatrix_arrays(clean, defs):
        for pin in pins:
            if pin is None:
                continue
            pin_key = f"GPIO{pin[1]}.GPIO_Pin_{pin[2:]}"
            owner = f"KeyMatrixPin({var_name})"
            if pin_key in seen:
                fails.append(
                    f"FAIL HW_DUPLICATE_PIN: 引脚 {pin_key} 被 {seen[pin_key]} 与 {owner} 重复初始化，请核对引脚分配"
                )
            else:
                seen[pin_key] = owner

    if re.search(r"\bBuzzer_Init\s*\(", clean):
        if "GPIOA.GPIO_Pin_6" in seen:
            fails.append(
                f"FAIL HW_DUPLICATE_PIN: 引脚 GPIOA.GPIO_Pin_6 被 {seen['GPIOA.GPIO_Pin_6']}() 与 Buzzer_Init() 重复初始化，请核对引脚分配"
            )
        else:
            seen["GPIOA.GPIO_Pin_6"] = "Buzzer_Init"
    return fails


def _missing_protocol_separators(source: str, spec: Path) -> list[tuple[int, str, str]]:
    # A delimiter is a task requirement, not part of the parser's generic signature.
    if not spec.is_file():
        return []
    text = spec.read_text(encoding="utf-8-sig")
    literal = chr(96)
    required = set(re.findall(literal + r"([A-Za-z_]\w*)[=:][^\n" + literal + "]*" + literal, text))
    if not required:
        return []
    out = []
    for fn, at, args in iter_calls(source, r"CmdParser_ParseKey(?:Val|ValNoCase|Int|Fixed|Csv)"):
        if len(args) >= 2 and _parse_c_string_literal(args[1]) in required:
            out.append((source.count("\n", 0, at) + 1, fn, _parse_c_string_literal(args[1])))
    return out


def _disjoint_arms(first: int, second: int, arms: list[tuple[int, int, int, bool]]) -> bool:
    left = {guard: yes for lo, hi, guard, yes in arms if lo < first < hi}
    return any(lo < second < hi and guard in left and yes != left[guard] for lo, hi, guard, yes in arms)


def _gated_pwm_call(code: str) -> bool:
    for lo, hi, guard, yes in if_arms(code):
        if yes and re.search(r"(?:\b(?:last_|prev_|old_)\w*\s*!=|!=\s*(?:last_|prev_|old_)\w*)", code[guard:lo]):
            if re.search(r"\bPWM_Set\s*\(", code[lo:hi]):
                return True
    return False


def _bound_role(ident: str) -> str | None:
    tokens = {
        t.upper()
        for part in ident.split("_")
        for t in re.findall(r"[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|\d+", part)
    }
    lo_hit = bool(tokens & {"MIN", "LOW", "LO"})
    hi_hit = bool(tokens & {"MAX", "HIGH", "HI"})
    if lo_hit and not hi_hit:
        return "low"
    if hi_hit and not lo_hit:
        return "high"
    return None


def _cm_mm_issues(source: str, definitions: dict[str, str]) -> tuple[list[str], list[str]]:
    active = active_c(source, comments=True)
    clean = mask_c(active, literals=True)
    fails: list[str] = []
    warns: list[str] = []
    number = r"(?:0[xX][0-9A-Fa-f]+|\d+)[UuLl]*"
    operand = rf"(?:[A-Za-z_]\w*|{number})"
    atom = rf"(?:\(\s*{operand}\s*\)|{operand})"
    compare = re.compile(
        rf"(?<![\w.])({atom})[ \t]*(?:<=|>=|==|!=|<|>)[ \t]*({atom})"
        r"(?![\w.])(?![ \t]*(?:[+*/%^-]|&(?!&)|\|(?!\|)))"
    )
    range_re = re.compile(r"(?<![\d.+-])(\d{1,5})[ \t]*(?:cm)?[ \t]*(?:[~～\-—]|到|至)[ \t]*(\d{1,5})[ \t]*cm(?![A-Za-z0-9_])", re.I)
    cm_re = re.compile(r"(?<![\d.+-])(\d{1,5})[ \t]*cm(?![A-Za-z0-9_])", re.I)
    mm_re = re.compile(r"(?<![\d.+-])(\d{1,6})[ \t]*mm(?![A-Za-z0-9_])", re.I)
    for comment in iter_comments(active):
        same_line = comment[0].splitlines()[0]
        ranges = [(int(a), int(b)) for a, b in range_re.findall(same_line)]
        cm_values = {int(value) for value in cm_re.findall(same_line)}
        for lo_v, hi_v in ranges:
            cm_values.add(lo_v)
            cm_values.add(hi_v)
        cm_values.discard(0)
        if not cm_values:
            continue
        extra_cm = {int(value) for value in cm_re.findall(range_re.sub(" ", same_line))}
        extra_cm.discard(0)
        lo_mm_values: set[int] = set()
        hi_mm_values: set[int] = set()
        neutral_mm_values: set[int] = set()
        for m in mm_re.finditer(same_line):
            val = int(m.group(1))
            ctx = same_line[max(0, m.start() - 12):m.start()]
            is_lo = bool(re.search(r"下限|最小|低限|\b(?:min|low|lo)\b", ctx, re.I))
            is_hi = bool(re.search(r"上限|最大|高限|\b(?:max|high|hi)\b", ctx, re.I))
            if is_lo and not is_hi:
                lo_mm_values.add(val)
            elif is_hi and not is_lo:
                hi_mm_values.add(val)
            else:
                neutral_mm_values.add(val)
        mm_values = lo_mm_values | hi_mm_values | neutral_mm_values
        valid_mm = {c * 10 for c in cm_values} | mm_values
        nonzero_ranges = [(min(a, b), max(a, b)) for a, b in ranges if a != 0 and b != 0]

        start = clean.rfind("\n", 0, comment.start()) + 1
        prefix = clean[start:comment.start()]
        definition = re.fullmatch(r"[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+(.+?)\s*", prefix)
        if definition:
            candidates = [definition.groups()]
        else:
            matches = list(compare.finditer(prefix))
            if len(matches) > 1:
                mm_idents = [
                    {s.strip("() ") for s in m.groups() if re.fullmatch(r"[A-Za-z_]\w*", s.strip("() ")) and "MM" in s.upper()}
                    for m in matches
                ]
                shared = set.intersection(*mm_idents) if all(mm_idents) else set()
                if not (len(cm_values) > 1 and shared):
                    matches = [matches[-1]]
            candidates = [m.groups() for m in matches]
            candidates.extend((right, left) for left, right in list(candidates))

        for name, value in candidates:
            if not re.fullmatch(r"[A-Za-z_]\w*", name.strip("() ")) or "MM" not in name.upper():
                continue
            named = resolve_token(name, definitions) if not definition else name
            vals = [v for v in (int_literal(resolve_token(value, definitions)), int_literal(named)) if v is not None]
            line = clean.count("\n", 0, comment.start()) + 1
            is_const_ident = (definition is not None) or (int_literal(resolve_token(name, definitions)) is not None)
            role = _bound_role(name) if is_const_ident else None
            if len(extra_cm) == 1:
                single_cm = next(iter(extra_cm))
                if single_cm * 10 in vals:
                    continue
            if not extra_cm and len(nonzero_ranges) == 1 and role is not None:
                lo_v, hi_v = nonzero_ranges[0]
                if role == "low":
                    target_cm = {lo_v}
                    target_valid = {lo_v * 10} | lo_mm_values | (neutral_mm_values - {hi_v * 10})
                else:
                    target_cm = {hi_v}
                    target_valid = {hi_v * 10} | hi_mm_values | (neutral_mm_values - {lo_v * 10})
                bad = next((v for v in vals if v not in target_valid and v % 100 == 0 and (v // 100) in target_cm), None)
                if bad is not None:
                    cm = bad // 100
                    fails.append(f"FAIL HW_CM_MM_10X: L{line} {name} 对应 {cm}cm，1cm=10mm，请改为 {cm * 10}U 或 ULTRASONIC_CM_TO_MM({cm})")
                    break
                continue
            bad = next((v for v in vals if v not in valid_mm and v % 100 == 0 and (v // 100) in cm_values), None)
            if bad is not None:
                cm = bad // 100
                fails.append(f"FAIL HW_CM_MM_10X: L{line} {name} 对应 {cm}cm，1cm=10mm，请改为 {cm * 10}U 或 ULTRASONIC_CM_TO_MM({cm})")
                break
            ambig = next((v for v in vals if v in valid_mm and v not in mm_values and v % 100 == 0 and (v // 100) in cm_values), None)
            if ambig is not None:
                warns.append(f"WARN HW_CM_MM_AMBIGUOUS: L{line} {name}={ambig} 同时匹配 {ambig // 10}cm(正确mm) 与 {ambig // 100}cm(10倍误写)，请核对单位或改用 ULTRASONIC_CM_TO_MM()")
                break
    return list(dict.fromkeys(fails)), list(dict.fromkeys(warns))


def cm_mm_failures(source: str, definitions: dict[str, str]) -> list[str]:
    return _cm_mm_issues(source, definitions)[0]


def _strip_directives(code: str) -> str:
    return re.sub(r"(?m)^[ \t]*#(?:[^\r\n\\]|\\(?:\r?\n|.))*", lambda m: re.sub(r"[^\r\n]", " ", m[0]), code)


def _parse_func_name(header: str) -> str | None:
    s = header.strip()
    if not s or "=" in s or "(" not in s:
        return None
    while s.endswith("]"):
        lb = s.rfind("[")
        if lb == -1:
            return None
        s = s[:lb].rstrip()
    if not s.endswith(")"):
        return None
    depth = 0
    lp = -1
    for i in range(len(s) - 1, -1, -1):
        if s[i] == ")":
            depth += 1
        elif s[i] == "(":
            depth -= 1
            if depth == 0:
                lp = i
                break
    if lp == -1:
        return None
    before = s[:lp].rstrip()
    if before.endswith(")"):
        depth = 0
        ilp = -1
        for i in range(len(before) - 1, -1, -1):
            if before[i] == ")":
                depth += 1
            elif before[i] == "(":
                depth -= 1
                if depth == 0:
                    ilp = i
                    break
        if ilp == -1:
            return None
        return _parse_func_name(before[ilp + 1:-1])
    m = re.search(r"([A-Za-z_]\w*)$", before)
    if not m:
        return None
    name = m.group(1)
    if name in {"if", "else", "for", "while", "switch", "do", "return", "sizeof", "typedef", "struct", "union", "enum"}:
        return None
    return name


def _extract_top_functions(code: str) -> list[tuple[str, int, str]]:
    """从顶层安全切分所有函数定义 (fn_name, body_start, body)，先隔离预处理行。"""
    plain = _strip_directives(code)
    funcs: list[tuple[str, int, str]] = []
    pos = 0
    n = len(plain)
    while pos < n:
        open_brace = plain.find("{", pos)
        if open_brace == -1:
            break
        close_brace = closing_delimiter(plain, open_brace, "{", "}")
        if close_brace is None:
            break
        prev_sep = max(plain.rfind(";", 0, open_brace), plain.rfind("}", 0, open_brace))
        fn_name = _parse_func_name(plain[prev_sep + 1:open_brace])
        if fn_name:
            funcs.append((fn_name, open_brace + 1, plain[open_brace + 1:close_brace]))
        pos = close_brace + 1
    return funcs


def _find_single_stmt_ctrl_start(body: str, pos: int) -> int | None:
    """若 pos 紧跟在一个或多个无花括号控制头之后，返回最外层控制头的绝对偏移。"""
    prev_sep = max(body.rfind("{", 0, pos), body.rfind("}", 0, pos))
    depth = 0
    for idx in range(prev_sep + 1, pos):
        ch = body[idx]
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == ";" and depth == 0:
            prev_sep = idx
    prefix = body[prev_sep + 1:pos]
    idx = 0
    n = len(prefix)
    while idx < n and prefix[idx].isspace():
        idx += 1
    ctrl_start = prev_sep + 1 + idx
    matched = False
    while idx < n:
        rest = prefix[idx:]
        m_cond = re.match(r"^(?:else\s+if|if|while|for)\s*\(", rest)
        if m_cond:
            end_p = closing_delimiter(rest, m_cond.end() - 1, "(", ")")
            if end_p is None:
                return None
            idx += end_p + 1
            matched = True
        else:
            m_kw = re.match(r"^(?:else|do)\b", rest)
            if not m_kw:
                return None
            idx += m_kw.end()
            matched = True
        while idx < n and prefix[idx].isspace():
            idx += 1
    return ctrl_start if matched else None


def _is_single_stmt_if_controlled(body: str, pos: int) -> bool:
    return _find_single_stmt_ctrl_start(body, pos) is not None


def _top_brace_spans(blk: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    pos = 0
    n = len(blk)
    while pos < n:
        ob = blk.find("{", pos)
        if ob == -1:
            break
        cb = closing_delimiter(blk, ob, "{", "}")
        if cb is None:
            break
        spans.append((ob, cb))
        pos = cb + 1
    return spans


def _has_unstarted_early_exit(blk: str, limit: int, always_start_pat: str, depth: int) -> bool:
    top_braces = _top_brace_spans(blk)
    for m in re.finditer(r"\b(?:return|break|continue)\b", blk[:limit]):
        pos = m.start()
        if depth >= 2:
            return True
        enclosing = [(lo, hi) for lo, hi in top_braces if lo < pos < hi]
        if not enclosing:
            return True
        b_lo, b_hi = enclosing[0]
        if b_hi >= limit:
            return True
        if not _block_guarantees_start(blk[b_lo + 1:pos], always_start_pat, depth + 1):
            return True
    return False


def _is_cond_expr_controlled(blk: str, pos: int) -> bool:
    prev_sep = max(blk.rfind("{", 0, pos), blk.rfind("}", 0, pos))
    depth = 0
    for idx in range(prev_sep + 1, pos):
        ch = blk[idx]
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == ";" and depth == 0:
            prev_sep = idx
    return bool(re.search(r"\?|&&|\|\|", blk[prev_sep + 1:pos]))


def _parse_statement_end(code: str, start: int) -> int | None:
    n = len(code)
    idx = start
    while idx < n and code[idx].isspace():
        idx += 1
    if idx >= n:
        return None
    if code[idx] == "{":
        cb = closing_delimiter(code, idx, "{", "}")
        return (cb + 1) if cb is not None else None
    rest = code[idx:]
    m_ctrl = re.match(r"^(?:else\s+if|if|while|for)\s*\(", rest)
    if m_ctrl:
        ep = closing_delimiter(rest, m_ctrl.end() - 1, "(", ")")
        if ep is None:
            return None
        end = _parse_statement_end(code, idx + ep + 1)
        if end is not None and m_ctrl.group(0).startswith("if"):
            m_else = re.match(r"^\s*else\b", code[end:])
            if m_else:
                end2 = _parse_statement_end(code, end + m_else.end())
                if end2 is not None:
                    return end2
        return end
    m_kw = re.match(r"^(?:else|do)\b", rest)
    if m_kw:
        return _parse_statement_end(code, idx + m_kw.end())
    depth = 0
    for j in range(idx, n):
        ch = code[j]
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == ";" and depth == 0:
            return j + 1
    return None


def _all_if_nodes(code: str) -> list[dict]:
    nodes: list[dict] = []
    for m in re.finditer(r"\bif\s*\(", code):
        guard = m.start()
        cond_end = closing_delimiter(code, m.end() - 1, "(", ")")
        if cond_end is None:
            continue
        after_cond = cond_end + 1
        n = len(code)
        t_idx = after_cond
        while t_idx < n and code[t_idx].isspace():
            t_idx += 1
        if t_idx >= n:
            continue
        if code[t_idx] == "{":
            t_hi = closing_delimiter(code, t_idx, "{", "}")
            if t_hi is None:
                continue
            then_start, then_end, then_after = t_idx + 1, t_hi, t_hi + 1
        else:
            then_after = _parse_statement_end(code, t_idx)
            if then_after is None:
                continue
            then_start, then_end = after_cond, then_after

        has_else = False
        else_is_elseif = False
        else_start = else_end = chain_end = then_after
        m_else = re.match(r"^\s*else\b", code[then_after:])
        if m_else:
            has_else = True
            e_pos = then_after + m_else.end()
            if re.match(r"^\s+if\b", code[e_pos:]):
                else_is_elseif = True
                end_chain = _parse_statement_end(code, e_pos)
                chain_end = end_chain if end_chain is not None else then_after
            else:
                e_idx = e_pos
                while e_idx < n and code[e_idx].isspace():
                    e_idx += 1
                if e_idx < n and code[e_idx] == "{":
                    e_hi = closing_delimiter(code, e_idx, "{", "}")
                    if e_hi is not None:
                        else_start, else_end, chain_end = e_idx + 1, e_hi, e_hi + 1
                else:
                    e_after = _parse_statement_end(code, e_pos)
                    if e_after is not None:
                        else_start, else_end, chain_end = e_pos, e_after, e_after

        is_elseif = bool(re.search(r"\belse\s*$", code[max(0, guard - 16):guard]))
        nodes.append({
            "guard": guard,
            "cond_end": cond_end,
            "then_start": then_start,
            "then_end": then_end,
            "has_else": has_else,
            "else_is_elseif": else_is_elseif,
            "else_start": else_start,
            "else_end": else_end,
            "chain_end": chain_end,
            "is_elseif": is_elseif,
        })
    return nodes


def _block_guarantees_start(blk: str, always_start_pat: str, depth: int = 0) -> bool:
    """判断代码块是否保证在所有无早退路径上都调用 always_start。"""
    if re.search(r"\bgoto\b", blk):
        return False
    top_braces = _top_brace_spans(blk)
    for _, at, _ in iter_calls(blk, always_start_pat):
        if (not any(lo < at < hi for lo, hi in top_braces)
                and _find_single_stmt_ctrl_start(blk, at) is None
                and not _is_cond_expr_controlled(blk, at)
                and not _has_unstarted_early_exit(blk, at, always_start_pat, depth)):
            return True
    if depth >= 2:
        return False
    for node in _all_if_nodes(blk):
        g = node["guard"]
        if node["is_elseif"] or not node["has_else"] or node["else_is_elseif"]:
            continue
        if any(lo < g < hi for lo, hi in top_braces):
            continue
        if _has_unstarted_early_exit(blk, g, always_start_pat, depth):
            continue
        if (_block_guarantees_start(blk[node["then_start"]:node["then_end"]], always_start_pat, depth + 1)
                and _block_guarantees_start(blk[node["else_start"]:node["else_end"]], always_start_pat, depth + 1)):
            return True
    return False


def _has_guaranteed_continuation_start(body: str, after: int, nodes: list[dict], al_pat: str) -> bool:
    ancestors: list[tuple[int, int, int]] = []
    for node in nodes:
        if node["then_start"] <= after <= node["then_end"]:
            ancestors.append((node["guard"], node["then_end"], node["chain_end"]))
        elif node["has_else"] and not node["else_is_elseif"] and node["else_start"] <= after <= node["else_end"]:
            ancestors.append((node["guard"], node["else_end"], node["chain_end"]))
    ancestors.sort(key=lambda x: x[0], reverse=True)
    ancestors.append((-1, len(body), len(body)))

    cur = after
    for _, arm_end, chain_end in ancestors:
        if cur <= arm_end:
            rem = body[cur:arm_end]
            if _block_guarantees_start(rem, al_pat):
                return True
            if _has_unstarted_early_exit(rem, len(rem), al_pat, 0):
                return False
        cur = max(cur, chain_end)
    return False


def capture_restart_warnings(code: str) -> list[str]:
    """检测同函数或跨辅助函数的仅换档重启 Capture_Start 漏采模式。"""
    top_funcs = _extract_top_functions(code)
    calls_setrate = {"Capture_SetRate"}
    calls_start = {"Capture_Start"}
    always_start = {"Capture_Start"}

    for _ in range(6):
        changed = False
        sr_pat = "|".join(re.escape(x) for x in sorted(calls_setrate))
        st_pat = "|".join(re.escape(x) for x in sorted(calls_start))
        al_pat = "|".join(re.escape(x) for x in sorted(always_start))
        for fn, _, body in top_funcs:
            if fn not in calls_setrate and re.search(rf"\b(?:{sr_pat})\s*\(", body):
                calls_setrate.add(fn)
                changed = True
            if fn not in calls_start and re.search(rf"\b(?:{st_pat})\s*\(", body):
                calls_start.add(fn)
                changed = True
            if fn not in always_start and _block_guarantees_start(body, al_pat):
                always_start.add(fn)
                changed = True
        if not changed:
            break

    # A direct return wrapper has exactly the same success code as Capture_Poll.
    polls = {"Capture_Poll"} | {fn for fn, _, body in top_funcs
                               if re.fullmatch(r"\s*return\s+Capture_Poll\s*\([^;]*\)\s*;\s*", body)}
    defs = object_macros(code)
    polls.update(k for k in defs if resolve_token(k, defs) == "Capture_Poll")
    ones = [re.escape(k) for k in defs if int_literal(resolve_token(k, defs)) == 1]
    one = r"\b(?:" + "|".join([r"1[uUlL]*", *ones]) + r")\b"
    poll_call = rf"\b(?:{'|'.join(sorted(polls))})\s*\("
    al_pat = "|".join(re.escape(x) for x in sorted(always_start))
    watch_pat = "|".join(re.escape(x) for x in sorted(calls_setrate | calls_start))
    warnings: list[str] = []

    for _, base, body in top_funcs:
        if not re.search(poll_call, body):
            continue
        status_vars = re.findall(rf"\b(\w+)\s*=(?!=)\s*{poll_call}", body)
        status = "|".join(status_vars) or r"(?!)"
        result = rf"(?:{poll_call}[^;]*?\)|\b(?:{status})\b)"
        operand = rf"(?:{result}|\(\s*{result}\s*\))"
        ok = rf"(?:{one}|\(\s*{one}\s*\))"
        success = re.compile(rf"(?:{operand}\s*==\s*{ok}|{ok}\s*==\s*{operand})")
        def gated_success(cond: str) -> bool:
            match = success.search(cond)
            # A guard before a direct Poll short-circuits the call itself.
            return bool(match and ("&&" in cond[match.end():] or
                        ("&&" in cond[:match.start()] and not re.search(poll_call, match[0]))))

        poll_or_timeout_re = re.compile(rf"{poll_call}|\b(?:{status}|status|st|result|poll)\s*(?:!=|==)|GetTimeoutMs")
        nodes = _all_if_nodes(body)
        calls = list(iter_calls(body, watch_pat))
        if not any(name in calls_setrate for name, _, _ in calls):
            # A successful Poll already stops DMA even if no rate change is needed.
            for node in nodes:
                cond = body[node["guard"]:node["cond_end"] + 1]
                if not gated_success(cond):
                    continue
                if not any(node["then_start"] <= at < node["then_end"] for _, at, _ in calls):
                    continue
                if node["has_else"] and _block_guarantees_start(body[node["else_start"]:node["else_end"]], al_pat):
                    continue
                if not _has_guaranteed_continuation_start(body, node["chain_end"], nodes, al_pat):
                    line = code.count("\n", 0, base + node["guard"]) + 1
                    warnings.append(f"FAIL HW_CAPTURE_RESTART_BRANCH: L{line} 成功帧附加条件不满足时可能漏重启")
                    break
            continue

        has_start = any(name in calls_start for name, _, _ in calls)
        warn_line: int | None = None
        # A return before the first rate change also skips the shared restart.
        for node in nodes:
            cond = body[node["guard"]:node["cond_end"] + 1]
            if success.search(cond):
                lo, hi = node["then_start"], node["then_end"]
            elif (re.search(rf"{result}\s*!=\s*1[uUlL]*\b", cond) and not node["has_else"]
                  and re.fullmatch(r"\s*return\b[^;]*;\s*", body[node["then_start"]:node["then_end"]])):
                lo, hi = node["chain_end"], len(body)
            else:
                continue
            first_rate = next((at for name, at, _ in calls if name in calls_setrate and lo <= at < hi), None)
            if first_rate is not None:
                prefix = body[lo:first_rate]
                if (_has_unstarted_early_exit(prefix, len(prefix), al_pat, 0)
                        and not _block_guarantees_start(prefix, al_pat)):
                    warn_line = code.count("\n", 0, base + lo) + 1
                    break

        for sr_name, sr_at, _ in calls:
            if warn_line is not None:
                break
            if sr_name not in calls_setrate:
                continue

            enclosing = []
            for node in nodes:
                if node["then_start"] <= sr_at < node["then_end"]:
                    enclosing.append((node, "then"))
                elif node["has_else"] and not node["else_is_elseif"] and node["else_start"] <= sr_at < node["else_end"]:
                    enclosing.append((node, "else"))

            if not enclosing:
                if sr_name not in always_start:
                    stmt_end = _parse_statement_end(body, sr_at)
                    after = stmt_end if stmt_end is not None else (sr_at + len(sr_name))
                    if not _has_guaranteed_continuation_start(body, after, nodes, al_pat):
                        warn_line = code.count("\n", 0, base + sr_at) + 1
                        break
                continue

            node, side = max(enclosing, key=lambda x: x[0]["guard"])
            cond_str = body[node["guard"]:node["cond_end"] + 1]
            if (poll_or_timeout_re.search(cond_str) or success.search(cond_str)) and not gated_success(cond_str):
                if sr_name not in always_start:
                    stmt_end = _parse_statement_end(body, sr_at)
                    after = stmt_end if stmt_end is not None else (sr_at + len(sr_name))
                    if not _has_guaranteed_continuation_start(body, after, nodes, al_pat):
                        warn_line = code.count("\n", 0, base + sr_at) + 1
                        break
                continue

            if node["has_else"] and not node["else_is_elseif"]:
                if (_block_guarantees_start(body[node["then_start"]:node["then_end"]], al_pat)
                        and _block_guarantees_start(body[node["else_start"]:node["else_end"]], al_pat)):
                    continue

            if not _has_guaranteed_continuation_start(body, node["chain_end"], nodes, al_pat):
                anchor = node["guard"] if side == "then" else node["else_start"]
                warn_line = code.count("\n", 0, base + anchor) + 1
                break

        if warn_line is not None:
            if has_start:
                warnings.append(f"FAIL HW_CAPTURE_RESTART_BRANCH: L{warn_line} 成功帧可能只在换档时重启，请检查未换档和提前返回路径。")
            else:
                warnings.append(f"WARN HW_CAPTURE_RESTART_BRANCH: L{warn_line} 换档后未见本函数重启，请确认由调用方重启或仅采单帧。")
    return warnings


def _rgb_polarity(text: str) -> set[str]:
    # Keep the device and polarity in one affirmative declaration.
    levels = set()
    device = r"(?:RGB(?:\s*LED)?|三色(?:LED|灯))"
    for clause in re.split(r"[\n，,。；;！？!?、]", text):
        if re.search(r"严禁|禁止|不得|不(?:是|能|可|要|用|得|采用|使用)?|非共|勿|切忌|排除|MAX7219|点阵|数码管", clause, re.I):
            continue
        for level in ("共阴", "共阳"):
            if re.search(rf"{device}.{{0,18}}?{level}|{level}.{{0,18}}?{device}", clause, re.I):
                levels.add(level)
    return levels


def rgb_polarity_failures(source: str, definitions: dict[str, str], proj_dir: Path) -> list[str]:
    for doc_name in ("TASK_SPEC.md", "ARCH.md"):
        try:
            levels = _rgb_polarity(decode_text((proj_dir / doc_name).read_bytes()))
        except (OSError, UnicodeError):
            continue
        if levels == {"共阴"}:
            return []
        if levels:
            break
    clean = mask_c(active_c(source), literals=True)
    fails: list[str] = []
    macros = {**definitions, **_integer_macros(mask_c(active_c(source, definite=True), literals=True))}
    for _, at, args in iter_calls(clean, "RgbLed_Init"):
        if len(args) != 7:
            continue
        if _channel_number(args[6], macros) == 0:
            line = clean.count("\n", 0, at) + 1
            fails.append(f"FAIL HW_RGB_POLARITY_MISMATCH: L{line} RgbLed_Init(..., 0U) 为共阴极性，正赛固定使用 4 脚直插共阳 RGB（COM=3.3V，低电平亮），请改为 1U")
    return fails


_CHANNEL_CAST = re.compile(
    r"\(\s*(?:u?int(?:8|16|32|64)_t|(?:(?:un)?signed\s+)?(?:char|short|int|long)|(?:un)?signed)\s*\)"
)


def _channel_number(expr: str, macros: dict[str, str]) -> int | None:
    seen = set()
    while True:
        expr = resolve_token(expr, {})
        if expr in seen:
            return None
        seen.add(expr)
        cast = _CHANNEL_CAST.match(expr)
        if cast:
            expr = expr[cast.end():]
        elif expr in macros:
            expr = macros[expr]
        else:
            return int_literal(expr)


def _integer_macros(src: str) -> dict[str, str]:
    # Keep casts inside object-like macros for _channel_number.
    macros = {}
    for name, value in re.findall(r"(?m)^[ \t]*#\s*define[ \t]+(\w+)[ \t]+([^\r\n]+)", src):
        value = value.strip()
        if macros.setdefault(name, value) != value:
            macros[name] = ""
    return macros


def _channel_failures(src: str) -> list[str]:
    macros = _integer_macros(src)
    code = re.sub(r"(?m)^[ \t]*#.*", "", src.replace("\\\n", " "))
    dynamic_key_init = False
    keys, sensors, enabled = set(), set(), set()
    key_reads, us_reads, async_reads = set(), set(), set()
    failures = []
    calls = (r"Key_(?:InitChannel|PollPressed|PollEvent|PollRepeat|IsDown)|"
             r"Ultrasonic_(?:PollDualAltMm|(?:Init|EnableExti|IsFresh|PollAsync(?:Median)?Mm)(?:Ch)?)")
    for name, _, args in iter_calls(code, calls):
        if name == "Ultrasonic_PollDualAltMm":
            us_reads.update((0, 1))
            async_reads.update((0, 1))
            continue
        if name.startswith("Ultrasonic_") and not name.endswith("Ch"):
            ch = 0
        else:
            ch = _channel_number(args[0], macros) if args else None
        if ch is None:
            if name == "Key_InitChannel" and len(args) == 3:
                dynamic_key_init = True
            continue
        if name == "Key_InitChannel":
            if not 0 <= ch < 6:
                failures.append(f"FAIL HW_KEY_CH_CONFLICT: Key_InitChannel 通道号 {ch} 越界（仅支持 0~5）")
            elif ch in keys:
                failures.append(f"FAIL HW_KEY_CH_CONFLICT: Key_InitChannel 通道 {ch} 被重复初始化，后一次会覆盖前一次")
            keys.add(ch)
        elif name.startswith("Key_"):
            key_reads.add(ch)
        elif name.startswith("Ultrasonic_Init"):
            sensors.add(ch)
        elif name.startswith("Ultrasonic_EnableExti"):
            enabled.add(ch)
        else:
            us_reads.add(ch)
            if "PollAsync" in name:
                async_reads.add(ch)
    for ch in sorted(key_reads - keys):
        if dynamic_key_init and 0 <= ch < 6:
            continue
        failures.append(f"FAIL HW_KEY_UNINIT_CHANNEL: 通道 {ch} (K{ch+1}) 未初始化，缺 Key_InitChannel({ch}U, ...)")
    for ch in sorted(us_reads):
        missing = []
        if ch not in sensors:
            missing.append(f"Ultrasonic_InitCh({ch}U, ...)")
        if ch in async_reads and ch not in enabled:
            missing.append(f"Ultrasonic_EnableExtiCh({ch}U)")
        if missing:
            failures.append(f"FAIL HW_ULTRASONIC_UNINIT_CH: 通道 {ch} 缺 " + "、".join(missing))
    return failures


def audit_main_c(main_c: Path, *, divided_echo_pins: tuple[str, ...] = (), board_profile: dict | None = None) -> list[str]:
    profile = board_profile if board_profile is not None else load_board_profile()
    fails = []
    source = user_sources(main_c)
    if not main_c.read_bytes().endswith(b"\n"):
        fails.append("FAIL HW_EOF_NEWLINE: User/main.c 末尾缺少换行符 (会触发 ARMCC #1-D 警告)")

    clean = active_c(source)
    src = mask_c(clean, literals=True)
    defs = object_macros(active_c(source, definite=True))
    fails.extend(cm_mm_failures(source, defs))
    fails.extend(msg for msg in capture_restart_warnings(src) if msg.startswith("FAIL "))
    fails.extend(rgb_polarity_failures(source, defs, main_c.parent.parent))
    if next(iter_calls(src, "FlashStore_Save"), None):
        try:
            check_flashstore_layout(ET.parse(main_c.parent.parent / "Project.uvprojx"))
        except (OSError, ET.ParseError, ValueError) as error:
            fails.append(f"FAIL HW_FLASHSTORE_PAGE: {error}")
    run_gpio = extract_func_body(src, "RunGPIO")
    if run_gpio:
        arms = if_arms(run_gpio)
        for _, reset_at, reset in iter_calls(run_gpio, "GPIO_ResetBits"):
            if len(reset) == 2 and reset[1] == "RGB_ALL":
                for _, set_at, set_args in iter_calls(run_gpio, "GPIO_SetBits"):
                    if reset_at < set_at and set_args and reset[0] == set_args[0] and not _disjoint_arms(reset_at, set_at, arms):
                        fails.append("FAIL HW_GPIO_GLITCH: RunGPIO 同一路径先全灭 RGB 再点亮，请更新差分掩码")
                        break
        pwm_body = extract_func_body(src, "PWM_Set")
        if (re.search(r"\bPWM_Set\s*\(", run_gpio) and not _gated_pwm_call(run_gpio)
                and re.search(r"\bTIM_SetCounter\s*\([^,]+,\s*0[Uu]?\s*\)", pwm_body)):
            fails.append("FAIL HW_PWM_RESET_LOOP: RunGPIO 反复调用会清零计数器的 PWM_Set，请只在参数变化时调用")

    # Check statically known minimum widths for literal sprintf into a local array.
    for offset, body in _iter_c_top_scopes(clean):
        code = mask_c(body, literals=True)
        buffers = {m[1]: int_literal(resolve_token(m[2], defs)) for m in re.finditer(
            r"\bchar\s+(\w+)\s*\[\s*(\w+)\s*\]", code)}
        for _, at, args in iter_calls(body, "sprintf"):
            if len(args) < 2 or buffers.get(args[0]) is None:
                continue
            fmt = _parse_c_string_literal(args[1])
            if fmt is None:
                continue
            needed = format_argument_count(fmt)
            if needed is None or needed > len(args) - 2:
                continue
            size = buffers[args[0]]
            known, _, _ = _estimate_fmt_lengths(fmt, args[2:], {})
            if known >= size:
                line = clean.count("\n", 0, offset + at) + 1
                fails.append(f"FAIL HW_SPRINTF_OVERFLOW: L{line} {args[0]}[{size}] 需至少 {known + 1} 字节（含 NUL）；改用 snprintf 并检查返回值")

    for fn_name in ("RunGPIO", "PollKey", "PollSerial"):
        fn_body = extract_func_body(src, fn_name)
        if fn_body and re.search(r"\bDelay_ms\s*\(", fn_body):
            fails.append(f"FAIL HW_BLOCKING_DELAY_IN_LOOP: {fn_name}() 中禁止调用阻塞 Delay_ms()")

    for tm in re.finditer(r"\b(Task\w*_(?:Enter|Service|Exit))\s*\(", src):
        tfn = tm.group(1)
        tfn_body = extract_func_body(src, tfn)
        if tfn_body and re.search(r"\bDelay_ms\s*\(", tfn_body):
            fails.append(f"FAIL HW_BLOCKING_DELAY_IN_LOOP: {tfn}() 中禁止调用阻塞 Delay_ms()，请改用 TaskFrame_StepElapsed() 或 PeriodGate_Ready()")

    if re.search(r"GPIOA\s*,\s*GPIO_Pin_(13|14|15)\b", src) or re.search(r"GPIOB\s*,\s*GPIO_Pin_(3|4)\b", src):
        fails.append("FAIL HW_FORBIDDEN_SWD_JTAG_PIN: 禁止占用 SWD/JTAG 引脚 (PA13/PA14/PA15/PB3/PB4)，请改用 PB10~PB15 或 PA1~PA6")
    if profile.get("oled_blocks_pb5_pb7", True) and (re.search(r"GPIOB\s*,\s*GPIO_Pin_(5|6|7)\b", src) or re.search(r"\bPwmOut_Init\s*\([^;]*\bTIM4\b", src)):
        fails.append("FAIL HW_OLED_BLOCKED_PIN: PB5/PB6/PB7 (及 TIM4) 被 OLED 模块物理遮挡无法接线，请改用 PA6/PA1 (无源蜂鸣器) 或 PB0/PB1/PB10 (正赛共阳 RGB)")

    fails.extend(audit_duplicate_pins(clean))
    wiring = parse_wiring(source, divided_echo_pins=divided_echo_pins, legacy=legacy_bench(main_c), board_profile=profile)
    for port in wiring["missing_gpio_clocks"]:
        fails.append(f"FAIL HW_GPIO_CLOCK_MISSING: GPIO_Init({port}, ...) 未见用户代码开启 RCC_APB2Periph_{port}")
    it = main_c.parent / "stm32f10x_it.c"
    for module, vector, handler in (("DualCap", "TIM2_IRQHandler", "DualCap_IRQHandler"),
                                    ("PulseGen", "DMA1_Channel3_IRQHandler", "PulseGen_DMA_IRQHandler"),
                                    ("WaveGen", "TIM3_IRQHandler", "WaveGen_TIM3_IRQHandler")):
        if module == "WaveGen":
            has_mod = next(iter_calls(src, r"WaveGen_Init(?:PwmRc|SpiDac)"), None)
        else:
            has_mod = next(iter_calls(src, module + "_Init"), None)
        if has_mod:
            if not it.is_file():
                fails.append(f"FAIL HW_IRQ_ROUTE: 缺少 stm32f10x_it.c 中的 {vector}")
                continue
            body = extract_func_body(mask_c(active_c(decode_text(it.read_bytes()), definite=True), literals=True), vector)
            if len(list(iter_calls(body, handler))) != 1 or function_spans(src, vector):
                fails.append(f"FAIL HW_IRQ_ROUTE: 核对 {vector} 唯一转发到 {handler}")
    for _, _, args in iter_calls(src, "ADC_DMACmd"):
        if (len(args) == 2 and resolve_token(args[0], defs) == "ADC2"
                and resolve_token(args[1], defs) in {"ENABLE", "1", "1U"}):
            fails.append("FAIL HW_ADC2_DMA: ADC2 无独立 DMA 请求，分时直流请用 Capture_ReadDcPinMv")
    for conflict in wiring["conflicts"]:
        pin, owners = conflict["pin"], conflict["owners"]
        if pin in {"DMA1_CH1", "DMA1_CH3"}:
            fails.append(f"FAIL HW_DMA_CONFLICT: {pin} " + ", ".join(owners))
        elif pin.startswith(("TIM1(", "TIM2(", "TIM3(", "TIM4(")):
            code = f"HW_{pin[:4]}_CONFLICT"
            fails.append(f"FAIL {code}: {pin} 有多个时基所有者：{', '.join(owners)}")
        elif pin in ("TIM1", "TIM4"):
            fails.append(f"FAIL HW_OLED_BLOCKED_PIN: {pin} {', '.join(owners)}")
        elif "考场保留引脚" in owners and not any(
            f"GPIO{pin[1]}.GPIO_Pin_{pin[2:]}" in item for item in fails
        ):
            fails.append(f"FAIL HW_BOARD_PIN_RESERVED: {pin} {', '.join(owners)}")
        elif any(owner.startswith(("PwmOut(", "Capture_TrigConfig", "Capture_ADC", "Servo_Init", "Breath_Init", "DualCap", "PulseGen", "SPL ")) for owner in owners):
            if len(owners) > 1:
                fails.append(f"FAIL HW_DUPLICATE_PIN: {pin} {', '.join(owners)}")

    capture = next(iter_calls(src, "Capture_Init"), None) is not None
    phase = next(iter_calls(src, "PhaseSync_Init"), None) is not None
    freqcap = next(iter_calls(src, "FreqCap_Init(?:Ex)?"), None) is not None
    if capture and next(iter_calls(src, ADC1_DRIVER_CALLS), None) is not None:
        fails.append("FAIL HW_ADC1_CONFLICT: AdcSimple 硬件采集会占用 Capture 的 ADC1；改用 Capture_ReadDcPinMv() 或纯换算")
    for _, _, args in iter_calls(src, r"AdcSimple_Read(?:Raw|AvgRaw|Mv)"):
        if args and re.fullmatch(r"GPIO_Pin_\d+", resolve_token(args[0], defs)):
            fails.append("FAIL HW_ADC_PIN_AS_CHANNEL: ReadRaw/AvgRaw/Mv 需要 ADC 通道号；引脚请用 ReadPinMv 等 Pin API")
    for _, _, args in iter_calls(src, r"AdcSimple_(?:Init|AddChannel|ReadPinRaw|ReadPinMv|ReadPinMvAuto|ReadPinPct)"):
        pair = _parse_port_pin(*args[:2], defs) if len(args) >= 2 else None
        if pair:
            port, number = pair
            if not ((port == "GPIOA" and 0 <= number <= 7) or (port == "GPIOB" and 0 <= number <= 1)):
                fails.append(f"FAIL HW_ADC_INVALID_PIN: {port}.GPIO_Pin_{number} 不属于 PA0..PA7 或 PB0..PB1 的 ADC1 引脚")
    if next(iter_calls(src, "OLED_ShowString"), None) and next(iter_calls(src, r"OLED_GFX_\w+|OledUi_\w+"), None):
        fails.append("FAIL HW_OLED_MIXED_API: OLED_ShowString 会直写屏；显存模式请统一走 OledUi 帧入口")
    if re.search(r"\bSerial_Printf\s*\(", src):
        fails.append("FAIL HW_RAW_SERIAL_PRINTF: Serial.h 无 Serial_Printf，请改用 SerialFmt_Printf() 或 Serial_SendString()")
    if freqcap and phase:
        fails.append("FAIL HW_FREQC_PHASESYNC_CONFLICT: FreqCap 与 PhaseSync 同占 TIM1/PA8")
    mm_as_cm = r"\b\w*_?cm\s*=\s*\w+_mm\s*/\s*1000[UuLl]*\b"
    if re.search(mm_as_cm, src):
        fails.append("FAIL HW_MM_TO_CM_BUG: 毫米转厘米应除以 10；保留毫米小数时取 mm / 10U 和 mm % 10U")
    if re.search(r"\bUart2_Init\s*\(", src) and re.search(r"GPIOA\s*,\s*GPIO_Pin_(2|3)\b", src):
        fails.append("FAIL HW_UART2_PIN_CONFLICT: Uart2_Init() 已占 PA2(TX)/PA3(RX)")

    for err in audit_oled_source(source)["errors"]:
        fails.append(f"FAIL {err['code']}: L{err['line']} {err['msg']}")

    # A successful read can legitimately return immediately. Require a visible rejection.
    success_test = (r"(?:AdcSimple_Read\w*|Dht11_Poll|CmdParser_Parse\w*)"
                    r"\s*\([^;{}]*\)\s*!=\s*0[Uu]?")
    for match in re.finditer(r"\bif\s*\(\s*" + success_test
                             + r"(?:\s*\|\|[^{};]+)?\s*\)\s*\{[^{}]{0,160}\bSerial(?:Fmt)?_\w+\s*\(\s*\"ERR",
                             clean):
        line = clean.count("\n", 0, match.start()) + 1
        fails.append(f"FAIL HW_BOOL_RET_INVERTED: L{line} 成功分支发送 ERR；检查 1=成功/0=失败")

    spec = main_c.parent.parent / "TASK_SPEC.md"
    for line, fn, prefix in _missing_protocol_separators(clean, spec):
        fails.append(f'FAIL HW_PARSEKEY_NO_EQ: L{line} {fn} 的 "{prefix}" 缺题面指定分隔符')

    for base, body in _iter_c_top_scopes(src):
        arms = if_arms(body)
        gate_calls = list(iter_calls(body, r"PeriodGate_Ready(?:Immediate)?"))
        resets = list(iter_calls(body, "PeriodGate_Reset"))
        for idx, (_, at, args) in enumerate(gate_calls):
            if len(args) != 3:
                continue
            gate = args[0]
            first = int_literal(resolve_token(args[2], defs))
            for _, later, others in gate_calls[idx + 1:]:
                if len(others) != 3 or others[0] != gate or _disjoint_arms(at, later, arms):
                    continue
                second = int_literal(resolve_token(others[2], defs))
                if first is None or second is None or first == second:
                    continue
                reset_between = any(at < off < later and params and params[0] == gate
                                    and not any(lo < off < hi for lo, hi, _, _ in arms)
                                    for _, off, params in resets)
                if not reset_between:
                    line = src.count("\n", 0, base + later) + 1
                    fails.append(f"FAIL HW_SHARED_PERIOD_GATE: L{line} {gate} 同一路径用于不同周期 {first}/{second} ms")
    if (not profile.get("has_onchip_dac", False)
            and re.search(r"\b(?:DAC_(?:Init|Cmd|SetChannel[12]Data|DMACmd|SoftwareTriggerCmd)|RCC_APB1Periph_DAC|TIM[5678]|RCC_APB1Periph_TIM[567]|RCC_APB2Periph_TIM8|ADC3|UART[45])\b|\bDAC\s*->", src)):
        fails.append("FAIL HW_MCU_MISSING_PERIPH: STM32F103C8(MD) 无片内 DAC/TIM5..8/ADC3/UART4..5，请改用 WaveGen(PWM+RC/SPI DAC)")

    km_pins = {p for _, pins in keymatrix_arrays(clean, defs) for p in pins if p}
    if re.search(r"\bGPIOC\s*,\s*GPIO_Pin_(14|15)\b", clean) or (km_pins & {"PC14", "PC15"}):
        fails.append("FAIL HW_FORBIDDEN_OSC_PIN: 禁止占用 32.768kHz 晶振引脚 (PC14/PC15)，请改用 PA5/PA7/PB10/PB11")
    if re.search(r"\bGPIOB\s*,\s*GPIO_Pin_2\b", clean) or ("PB2" in km_pins):
        fails.append("FAIL HW_FORBIDDEN_BOOT1_PIN: 禁止占用 BOOT1 引脚 (PB2)，请改用 PA5/PA7/PB10/PB11")

    us_echo_pins: list[tuple[str, int]] = []
    for um in re.finditer(r"\bUltrasonic_Init\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        ep = _parse_port_pin(um.group(3), um.group(4), defs)
        if ep is not None:
            us_echo_pins.append(ep)
            if ep not in FT_USABLE_PINS and f"P{ep[0][-1]}{ep[1]}" not in divided_echo_pins:
                fails.append(
                    f"FAIL HW_ULTRASONIC_ECHO_NOT_FT: HC-SR04 Echo 为 5V 电平，{ep[0]}.GPIO_Pin_{ep[1]} 非 5V 容忍(FT)引脚，请改用 PB14/PB11/PA8/PA11"
                )
    for um in re.finditer(r"\bUltrasonic_InitCh\s*\(\s*[^,]+\s*,\s*[^,]+\s*,\s*[^,]+\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        ep = _parse_port_pin(um.group(1), um.group(2), defs)
        if ep is not None:
            us_echo_pins.append(ep)
            if ep not in FT_USABLE_PINS and f"P{ep[0][-1]}{ep[1]}" not in divided_echo_pins:
                fails.append(
                    f"FAIL HW_ULTRASONIC_ECHO_NOT_FT: HC-SR04 Echo 为 5V 电平，{ep[0]}.GPIO_Pin_{ep[1]} 非 5V 容忍(FT)引脚，请改用 PB14/PB11/PA8/PA11"
                )

    if re.search(r"\bUltrasonic_Poll(?:Async(?:Median)?Mm(?:Ch)?|DualAltMm)\s*\(", clean) and not re.search(r"\bUltrasonic_EnableExti(?:Ch)?\s*\(", clean):
        fails.append("FAIL HW_ULTRASONIC_NO_EXTI: 调用了 Ultrasonic_PollAsync*/PollDualAltMm 但未调用 Ultrasonic_EnableExti*，回波中断不会触发")
    if phase and ("GPIOA", 8) in us_echo_pins and not any("HW_PA8_CONFLICT" in f for f in fails):
        fails.append("FAIL HW_PA8_CONFLICT: PhaseSync_Init() 占用 PA8 (TIM1_CH1)，Ultrasonic Echo 请改用 PB14")

    enc_pins: list[tuple[str, int]] = []
    if re.search(r"\bEncoder_EnableExti\s*\(", clean):
        for em in re.finditer(r"\bEncoder_Init\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
            pa = _parse_port_pin(em.group(1), em.group(2), defs)
            pb = _parse_port_pin(em.group(3), em.group(4), defs)
            if pa is not None:
                enc_pins.append(pa)
            if pb is not None:
                enc_pins.append(pb)
        if len(enc_pins) >= 2 and enc_pins[0][1] == enc_pins[1][1]:
            fails.append(
                f"FAIL HW_EXTI_LINE_CONFLICT: Encoder A/B 引脚共用 EXTI{enc_pins[0][1]} 线，AFIO->EXTICR 会互相覆盖"
            )

    if re.search(r"\bUltrasonic_EnableExti(?:Ch)?\s*\(", clean) and len(us_echo_pins) >= 2:
        if us_echo_pins[0][1] == us_echo_pins[1][1]:
            fails.append(
                f"FAIL HW_EXTI_LINE_CONFLICT: 双超声波 Echo ({us_echo_pins[0][0]}.GPIO_Pin_{us_echo_pins[0][1]} 与 {us_echo_pins[1][0]}.GPIO_Pin_{us_echo_pins[1][1]}) 共用 EXTI{us_echo_pins[0][1]} 线，AFIO->EXTICR 会互相覆盖"
            )

    if re.search(r"\bUltrasonic_EnableExti(?:Ch)?\s*\(", clean) and us_echo_pins and enc_pins:
        for ep in us_echo_pins:
            for ecp in enc_pins:
                if ep[1] == ecp[1]:
                    fails.append(
                        f"FAIL HW_EXTI_LINE_CONFLICT: Ultrasonic Echo ({ep[0]}.GPIO_Pin_{ep[1]}) 与 Encoder ({ecp[0]}.GPIO_Pin_{ecp[1]}) 共用 EXTI{ep[1]} 线，AFIO->EXTICR 会互相覆盖"
                    )

    fails.extend(_channel_failures(src))

    polls_by_fn = {}
    calls_by_fn = {}
    for base_off, body in _iter_c_top_scopes(src):
        prefix = src[max(0, base_off - 120):base_off]
        signature = re.search(r"([A-Za-z_]\w*)\s*\([^)]*\)\s*$", prefix)
        if not signature:
            continue
        name = signature[1]
        arms = if_arms(body)
        polls = []
        for mode, at, args in iter_calls(body, r"Key_Poll(?:Pressed|Event|Repeat)"):
            if args:
                token = resolve_token(args[0], defs)
                number = int_literal(token)
                polls.append((number if number is not None else token, mode, at))
        polls_by_fn[name] = (polls, arms)
        calls_by_fn[name] = list(iter_calls(body, r"[A-Za-z_]\w*"))

    for name, (polls, arms) in polls_by_fn.items():
        for index, (ch, mode, at) in enumerate(polls):
            if any(other == ch and not _disjoint_arms(at, off, arms) for other, _, off in polls[index + 1:]):
                fails.append(f"FAIL HW_KEY_MULTI_POLL: {name} 同一路径对按键通道 {ch} 调用多次轮询，可能消费边沿")
                break
    main_polls, main_arms = polls_by_fn.get("main", ([], []))
    for name, offset, _ in calls_by_fn.get("main", []):
        if name == "main" or name not in polls_by_fn:
            continue
        task_channels = {ch for ch, _, _ in polls_by_fn[name][0]}
        for ch, _, direct_offset in main_polls:
            if ch in task_channels and not _disjoint_arms(direct_offset, offset, main_arms):
                fails.append(f"FAIL HW_KEY_MULTI_POLL: main 和实际调用的 {name} 都轮询通道 {ch}")

    for dm in re.finditer(r"[/%]\s*(?:\(\s*)?\+?(?:0[xX]0+|0+)[UuLl]*(?![\w.])", src):
        ln = src.count("\n", 0, dm.start()) + 1
        fails.append(f"FAIL HW_DIV_ZERO_LITERAL: L{ln} 检测到字面量除零/模零")

    for stmt_m in re.finditer(r"[^;{}]+;", clean):
        stmt = stmt_m.group(0)
        if re.search(r"V(?:[^A-Za-z]|$)", stmt) and re.search(r"(?i)(?<![A-Za-z0-9_])(?:[A-Za-z_]\w*_)?mv\s*/\s*100[UuLl]?(?!\d)", stmt):
            if re.search(r"(?i)(?<![A-Za-z0-9_])(?:[A-Za-z_]\w*_)?mv\s*%\s*100[UuLl]?(?!\d)", stmt) or re.search(r"%[0-9.\-]*02[ud]", stmt):
                ln = clean.count("\n", 0, stmt_m.start()) + 1
                fails.append(f"FAIL HW_MV_DIV_100: L{ln} 检测到 *_mv / 100 格式化输出（毫伏转伏会放大 10 倍），请改用 mv / 1000U 与 (mv / 10U) % 100U")

    glyph_sizes = _collect_glyph_array_sizes(clean)
    if glyph_sizes:
        for gm in re.finditer(r"\bOledUi_DrawGlyphs16x16(?:Ex)?\s*\(\s*[^,]+\s*,\s*[^,]+\s*,\s*([^,]+)\s*,\s*([^,)]+)", clean):
            arg3 = gm.group(1).strip()
            arg4 = re.sub(r"\(\s*[A-Za-z_]\w*\s*\)", "", gm.group(2)).strip()
            arg4 = resolve_token(arg4, defs)
            arr_name = ""
            off = 0
            m_idx = re.fullmatch(r"&\s*([A-Za-z_]\w*)\s*\[\s*(\d+)[UuLl]*\s*\]", arg3)
            m_add = re.fullmatch(r"([A-Za-z_]\w*)\s*\+\s*(\d+)[UuLl]*", arg3)
            m_bare = re.fullmatch(r"([A-Za-z_]\w*)", arg3)
            if m_idx:
                arr_name, off = m_idx.group(1), int(m_idx.group(2))
            elif m_add:
                arr_name, off = m_add.group(1), int(m_add.group(2))
            elif m_bare:
                arr_name, off = m_bare.group(1), 0
            m_cnt = re.fullmatch(r"(\d+)[UuLl]*", arg4)
            if arr_name in glyph_sizes and m_cnt:
                cnt = int(m_cnt.group(1))
                if off + cnt > glyph_sizes[arr_name]:
                    ln = clean.count("\n", 0, gm.start()) + 1
                    fails.append(
                        f"FAIL HW_GLYPH_ARRAY_OOB: L{ln} 字库数组 {arr_name}[{off}] 起取 {cnt} 字越界（数组仅 {glyph_sizes[arr_name]} 字），请核对 gen_oled_font.py 字库索引"
                    )

    return fails


def _collect_glyph_array_sizes(clean: str) -> dict[str, int]:
    sizes: dict[str, int] = {}
    macros = object_macros(clean)
    for am in re.finditer(r"\buint16_t\s+(\w+)\s*\[\s*(\w+)\s*\]\s*\[\s*16[Uu]?\s*\]", clean):
        size = int_literal(resolve_token(am[2], macros))
        if size is not None:
            sizes[am[1]] = size
    return sizes


def collect_oled_warnings(main_c: Path) -> list[str]:
    src = user_sources(main_c)
    oled_rep = audit_oled_source(src)
    warns = [f"WARN {w['code']}: L{w['line']} {w['msg']}" for w in oled_rep.get("warnings", [])]
    clean = active_c(src)
    code = mask_c(clean, literals=True)
    defs = object_macros(active_c(src, definite=True))
    warns.extend(_cm_mm_issues(src, defs)[1])
    if "GPIO_Init" in code or "TIM_" in code:
        warns.extend(f"WARN HW_SPL_UNRESOLVED: {msg}" for msg in parse_wiring(src)["confirmations"]
                     if msg.startswith("SPL "))
    warns.extend(msg for msg in capture_restart_warnings(code) if msg.startswith("WARN "))
    if "KeyMatrix_Init" in code:
        warns.extend(f"WARN HW_KEYMATRIX_PIN_UNKNOWN: {msg}" for msg in parse_wiring(src)["confirmations"]
                     if msg.startswith("KeyMatrix_"))
    run_gpio = extract_func_body(code, "RunGPIO")
    if (run_gpio and re.search(r"\bPWM_Set\s*\(", run_gpio) and not _gated_pwm_call(run_gpio)
            and not extract_func_body(code, "PWM_Set")):
        warns.append("WARN HW_PWM_RESET_LOOP_UNVERIFIED: 查明 PWM_Set 是否重置计数；若会重置，仅在参数变化时调用")
    for first, last, guard, yes in if_arms(code):
        if not yes or not re.search(r"Key_(?:Poll\w*|IsDown)\s*\(", code[guard:first]):
            continue
        body = code[first + 1:last]
        if not re.search(r"\b(?:if|else|return)\b", body) and all(
            re.search(rf"\b{names}\s*\(", body)
            for names in ("TaskFrame_SwitchNext", "(?:SoftTimer_Start|Task1_OnKey)")
        ):
            ln = code.count("\n", 0, first) + 1
            warns.append(f"WARN HW_KEY_DUAL_ACTION: L{ln} 同一次按键启动并切页，核对首按预期页面")
    for fm in re.finditer(r'\b(?:OledUi_Draw\w*|SerialFmt_Printf\w*|sprintf)\s*\([^;{}]*?"[^"]*%[0-9.\-+ ]*[fFeEgG][^"]*"', clean):
        ln = clean.count("\n", 0, fm.start()) + 1
        warns.append(f"WARN HW_FLOAT_PRINTF: L{ln} 检测到 %f 浮点格式化，F103 无 FPU 建议改用 MathKit_SplitFixed 或 AdcSimple_MvToDec*")
    if "PhaseSync_Init(" in clean and ("CmdParser_" in clean or "Serial_GetRxByte" in clean):
        for pm in re.finditer(r"\bPhaseSync_Service\s*\(\s*1[Uu]?\s*\)", clean):
            ln = clean.count("\n", 0, pm.start()) + 1
            warns.append(f"WARN HW_PHASESYNC_ALWAYS_ON: L{ln} 检测到 PhaseSync_Service(1U) 硬编码常开；若题面要求仅串口启动，请改传使能标志（如 scope_on）防提前输出")
    return warns


def main() -> int:
    parser = argparse.ArgumentParser(description="STM32 硬件红线静态筛查")
    parser.add_argument("proj_dir", help="工程目录路径")
    parser.add_argument("--warn-only", action="store_true", help="保留 FAIL/WARN 文本，规则命中仍返回 0")
    parser.add_argument("--echo-divided", action="append", default=[], type=str.upper, metavar="PIN",
                        help="已实测经分压/电平转换后不超过 VDDA 的 Echo 引脚，可重复")
    parser.add_argument("--profile", default=None, help="可选板型配置文件路径（默认加载内置考场配置）")
    args = parser.parse_args()

    proj_dir = Path(args.proj_dir)
    main_c = proj_dir / "User" / "main.c"
    if not main_c.exists():
        print(f"FAIL HW_MISSING_FILE: {main_c}")
        return 2
    if any(not re.fullmatch(r"P[AB](?:[0-9]|1[0-5])", pin) for pin in args.echo_divided):
        parser.error("--echo-divided 需要 PA0..PB15 形式的引脚名")
    try:
        profile = load_board_profile(args.profile)
        fails = audit_main_c(main_c, divided_echo_pins=tuple(args.echo_divided), board_profile=profile)
        warns = collect_oled_warnings(main_c)
    except (OSError, UnicodeError) as error:
        print(f"FAIL HW_SOURCE_READ: {error}")
        return 2
    for w in warns:
        print(w)
    if fails:
        for f in fails:
            print(f)
        return 0 if args.warn_only else 1
    print("UNVERIFIED HW_AUDIT: 文本筛查未命中已知模式；控制流、缓冲区安全和电气行为未验证。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
