import argparse
import ast
import json
import math
import operator
import sys

SAFE_NAMES = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}

SAFE_FUNCS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "log": math.log,
    "log10": math.log10,
    "log2": math.log2,
    "exp": math.exp,
    "pow": math.pow,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
    "deg": math.degrees,
    "rad": math.radians,
    "hypot": math.hypot,
    "gcd": math.gcd,
}

BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_ast(node):
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ValueError("Only numeric constants are allowed")
    if isinstance(node, ast.Name):
        if node.id in SAFE_NAMES:
            return SAFE_NAMES[node.id]
        raise ValueError(f"Disallowed name: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in BIN_OPS:
        lhs = _eval_ast(node.left)
        rhs = _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(rhs) > 1000:
            raise ValueError("Exponent too large")
        return BIN_OPS[type(node.op)](lhs, rhs)
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPS:
        return UNARY_OPS[type(node.op)](_eval_ast(node.operand))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCS or node.keywords:
            raise ValueError("Disallowed function call")
        args = [_eval_ast(a) for a in node.args]
        return SAFE_FUNCS[node.func.id](*args)
    raise ValueError(f"Disallowed expression node: {type(node).__name__}")


def cmd_eval(args) -> dict:
    tree = ast.parse(args.expr, mode="eval")
    val = _eval_ast(tree)
    return {"ok": True, "expr": args.expr, "value": val}


def cmd_timer(args) -> dict:
    clk = float(args.clk)
    target = float(args.hz)
    duty = float(args.duty)
    if clk <= 0 or target <= 0 or not (0.0 <= duty <= 100.0):
        raise ValueError("Invalid clk, hz or duty")
    max_cnt = 65535 if duty == 100.0 else 65536
    best = (math.inf, 0, 0)
    for psc1 in range(1, 65537):
        ideal = clk / (target * psc1)
        if ideal < 1.0:
            break
        for cnt in {max(2, min(max_cnt, math.floor(ideal))), max(2, min(max_cnt, math.ceil(ideal)))}:
            cand = (abs(clk / (psc1 * cnt) - target), -cnt, psc1)
            if cand < best:
                best = cand
    err, neg_cnt, psc1 = best
    cnt = -neg_cnt
    ccr = min(65535, math.floor(cnt * duty / 100.0 + 0.5))
    actual_hz = clk / (psc1 * cnt)
    return {
        "ok": True,
        "psc": psc1 - 1,
        "arr": cnt - 1,
        "ccr": ccr,
        "actual_hz": round(actual_hz, 6),
        "freq_err_pct": round(100.0 * err / target, 6),
        "actual_duty_pct": round(100.0 * ccr / cnt, 4),
    }


def cmd_divider(args) -> dict:
    r1 = float(args.r1)
    r2 = float(args.r2)
    vin_max = float(args.vin_max)
    vref = float(args.vref)
    if r1 <= 0 or r2 <= 0 or vref <= 0:
        raise ValueError("r1, r2, vref must be > 0")
    ratio = r2 / (r1 + r2)
    vout_max = vin_max * ratio
    adc_raw = round(vout_max / vref * 4095.0)
    safe = 0.0 <= vout_max <= vref
    return {
        "ok": safe,
        "ratio": round(ratio, 6),
        "vout_max_v": round(vout_max, 4),
        "vref_v": vref,
        "adc_raw_at_max": adc_raw,
        "safe_for_stm32_adc": safe,
        "c_example": f"AdcSimple_ScaleDividerMv(adc_mv, {int(round(r1))}U, {int(round(r2))}U)",
    }


def cmd_rc(args) -> dict:
    r = float(args.r)
    c = float(args.c)
    if r <= 0 or c <= 0:
        raise ValueError("r and c must be > 0")
    tau = r * c
    fc = 1.0 / (2.0 * math.pi * tau)
    res = {"ok": True, "tau_s": tau, "fc_hz": round(fc, 4)}
    if args.hz is not None:
        f = float(args.hz)
        x = 2.0 * math.pi * f * tau
        lp_gain = 1.0 / math.hypot(1.0, x)
        hp_gain = x / math.hypot(1.0, x)
        res.update({
            "at_hz": f,
            "lp_gain": round(lp_gain, 6),
            "lp_db": round(20.0 * math.log10(max(lp_gain, 1e-12)), 3),
            "lp_phase_deg": round(-math.degrees(math.atan(x)), 2),
            "hp_gain": round(hp_gain, 6),
            "hp_db": round(20.0 * math.log10(max(hp_gain, 1e-12)), 3),
        })
    return res


def cmd_ntc(args) -> dict:
    r25 = float(args.r25)
    beta = float(args.beta)
    rpull = float(args.rpull)
    tmin, tmax, step = int(args.tmin), int(args.tmax), int(args.step)
    if step <= 0 or tmin > tmax:
        raise ValueError("Invalid tmin/tmax/step")
    t25_k = 298.15
    adcs = []
    temps_c10 = []
    for tc in range(tmin, tmax + 1, step):
        tk = tc + 273.15
        r_ntc = r25 * math.exp(beta * (1.0 / tk - 1.0 / t25_k))
        ratio = (r_ntc / (rpull + r_ntc)) if args.mode == "low" else (rpull / (rpull + r_ntc))
        adcs.append(int(round(ratio * 4095.0)))
        temps_c10.append(tc * 10)
    c_code = (
        f"static const int32_t ntc_adc[{len(adcs)}] = {{{', '.join(map(str, adcs))}}};\n"
        f"static const int32_t ntc_c10[{len(temps_c10)}] = {{{', '.join(map(str, temps_c10))}}};\n"
        f"/* 查表: temp_c10 = MathKit_LutInterp(adc_raw, ntc_adc, ntc_c10, {len(adcs)}U); */"
    )
    return {"ok": True, "count": len(adcs), "mode": args.mode, "ntc_adc": adcs, "ntc_c10": temps_c10, "c_code": c_code}


def cmd_lut(args) -> dict:
    n = int(args.n)
    lo, hi = int(args.min), int(args.max)
    if n < 2 or lo > hi:
        raise ValueError("Invalid n or min/max")
    vals = []
    for i in range(n):
        if args.kind == "sin":
            norm = 0.5 * (1.0 + math.sin(2.0 * math.pi * i / n))
        elif args.kind == "tri":
            ph = (i / n)
            norm = (2.0 * ph) if ph < 0.5 else (2.0 * (1.0 - ph))
        else:
            norm = i / (n - 1)
        vals.append(int(round(lo + norm * (hi - lo))))
    c_code = f"static const uint16_t {args.name}[{n}] = {{{', '.join(f'{v}U' for v in vals)}}};"
    return {"ok": True, "kind": args.kind, "n": n, "values": vals, "c_code": c_code}


def cmd_notes(args) -> dict:
    oct_num = int(args.octave)
    semis = [0, 2, 4, 5, 7, 9, 11]
    names = ["1(C)", "2(D)", "3(E)", "4(F)", "5(G)", "6(A)", "7(B)"]
    table = {}
    for name, st in zip(names, semis):
        midi = (oct_num + 1) * 12 + st
        hz = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        table[name] = int(round(hz))
    return {"ok": True, "octave": oct_num, "notes_hz": table}


def cmd_fit(args) -> dict:
    pts = []
    for item in args.points.split(","):
        item = item.strip()
        if not item:
            continue
        x_s, y_s = item.split(":")
        pts.append((float(x_s), float(y_s)))
    if len(pts) < 2:
        raise ValueError("Need at least 2 points x:y")
    n = len(pts)
    sx = sum(p[0] for p in pts)
    sy = sum(p[1] for p in pts)
    sxx = sum(p[0] * p[0] for p in pts)
    sxy = sum(p[0] * p[1] for p in pts)
    denom = n * sxx - sx * sx
    if abs(denom) < 1e-12:
        raise ValueError("Collinear x values")
    k = (n * sxy - sx * sy) / denom
    b = (sy - k * sx) / n
    max_err = max(abs(y - (k * x + b)) for x, y in pts)
    sc = int(args.scale)
    return {
        "ok": True,
        "k": round(k, 6),
        "b": round(b, 6),
        "scale": sc,
        "k_scaled": int(round(k * sc)),
        "b_scaled": int(round(b * sc)),
        "max_abs_err": round(max_err, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 离线一行命令数学与电路计算器")
    parser.add_argument("--json", action="store_true", help="输出紧凑 JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_eval = sub.add_parser("eval", help="安全数学表达式求值")
    p_eval.add_argument("expr")

    p_tim = sub.add_parser("timer", help="STM32 定时器 PSC/ARR/CCR 寻优")
    p_tim.add_argument("--clk", type=float, default=72000000)
    p_tim.add_argument("--hz", type=float, required=True)
    p_tim.add_argument("--duty", type=float, default=50.0)

    p_div = sub.add_parser("divider", help="电阻分压与 ADC 安全范围校验")
    p_div.add_argument("--vin-max", type=float, required=True)
    p_div.add_argument("--r1", type=float, required=True)
    p_div.add_argument("--r2", type=float, required=True)
    p_div.add_argument("--vref", type=float, default=3.3)

    p_rc = sub.add_parser("rc", help="一阶 RC 截止频率与幅相计算")
    p_rc.add_argument("--r", type=float, required=True)
    p_rc.add_argument("--c", type=float, required=True)
    p_rc.add_argument("--hz", type=float, default=None)

    p_ntc = sub.add_parser("ntc", help="生成 NTC 热敏电阻 C89 查找表")
    p_ntc.add_argument("--r25", type=float, default=10000)
    p_ntc.add_argument("--beta", type=float, default=3950)
    p_ntc.add_argument("--rpull", type=float, default=10000)
    p_ntc.add_argument("--tmin", type=int, default=0)
    p_ntc.add_argument("--tmax", type=int, default=80)
    p_ntc.add_argument("--step", type=int, default=5)
    p_ntc.add_argument("--mode", choices=("low", "high"), default="low")

    p_lut = sub.add_parser("lut", help="生成 C89 波形查找表")
    p_lut.add_argument("--kind", choices=("sin", "tri", "saw"), default="sin")
    p_lut.add_argument("--n", type=int, default=64)
    p_lut.add_argument("--min", type=int, default=0)
    p_lut.add_argument("--max", type=int, default=4095)
    p_lut.add_argument("--name", default="g_wave_lut")

    p_notes = sub.add_parser("notes", help="十二平均律音阶频率表")
    p_notes.add_argument("--octave", type=int, default=4)

    p_fit = sub.add_parser("fit", help="最小二乘线性回归")
    p_fit.add_argument("--points", required=True)
    p_fit.add_argument("--scale", type=int, default=1000)

    args = parser.parse_args()
    dispatch = {
        "eval": cmd_eval,
        "timer": cmd_timer,
        "divider": cmd_divider,
        "rc": cmd_rc,
        "ntc": cmd_ntc,
        "lut": cmd_lut,
        "notes": cmd_notes,
        "fit": cmd_fit,
    }
    try:
        res = dispatch[args.cmd](args)
        print(json.dumps(res, ensure_ascii=False, indent=None if args.json else 2))
        return 0 if res.get("ok", True) else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
