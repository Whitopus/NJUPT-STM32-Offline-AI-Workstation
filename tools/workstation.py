import argparse
from decimal import Decimal, DecimalException
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

from circuit import analyze_linear, low_side_motor
from source_review import review_source
from answer_review import review_answer

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "knowledge/f103c8.json").read_text(encoding="utf-8"))
LAB_PATH = ROOT / "knowledge/lab-instruments.json"
LAB_PROFILE = json.loads(LAB_PATH.read_text(encoding="utf-8")) if LAB_PATH.exists() else {"sources": {}, "facts": []}
OLED_PATH = ROOT / "knowledge/oled-layouts.json"
OLED_PROFILE = json.loads(OLED_PATH.read_text(encoding="utf-8")) if OLED_PATH.exists() else {"sources": {}, "facts": []}
HW_PATH = ROOT / "knowledge/my-hardware.json"
HW_PROFILE = json.loads(HW_PATH.read_text(encoding="utf-8")) if HW_PATH.exists() else {"sources": {}, "facts": []}


def number(value, name, lower=None, upper=None):
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected a number")
    result = float(value)
    if not math.isfinite(result) or (lower is not None and result < lower) or (upper is not None and result > upper):
        raise ValueError(f"{name}: value out of range")
    return result


def lookup(query):
    query = query.strip().casefold()
    if not query or len(query) > 200:
        raise ValueError("Provide a 1–200 character query")
    tokens = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]{2,}", query)
    rows = []
    all_facts = PROFILE["facts"] + LAB_PROFILE.get("facts", []) + OLED_PROFILE.get("facts", []) + HW_PROFILE.get("facts", [])
    all_sources = {**PROFILE["sources"], **LAB_PROFILE.get("sources", {}), **OLED_PROFILE.get("sources", {}), **HW_PROFILE.get("sources", {})}
    for key, keywords, summary, (source, page, section) in all_facts:
        searchable = (key + " " + keywords + " " + summary).casefold()
        score = (5 if query in searchable else 0) + sum(2 if len(term) > 3 else 1 for term in tokens if term in searchable)
        if score:
            rows.append((score, {"id": key, "fact": summary, "document": source, "pdf_page": page,
                                "section": section, **all_sources[source]}))
    rows.sort(key=lambda row: -row[0])
    requested = re.findall(r"(?<![a-z0-9_])(?:adc[12]|usart[123]_(?:tx|rx)|tim[1-4]_(?:ch[1-4]|up|trig|com))(?![a-z0-9_])", query)
    dma_context = "dma" in query
    mappings = []
    if dma_context:
        for request in dict.fromkeys(requested):
            channel = PROFILE["dma"].get(request.upper())
            mappings.append({"request": request.upper(), "channel": channel,
                             "status": "verified mapping" if channel else "not in this database"})
    return {"part": PROFILE["part"], "query": query, "matches": [entry for _, entry in rows[:5]],
            "dma_request_mappings": mappings,
            "mapping_source": "RM0008 Rev17 p.280 figure 50" if mappings else None}



def pwm(clock_hz, target_hz, duty_percent):
    clock = number(clock_hz, "clock_hz", 1, 72_000_000)
    frequency = number(target_hz, "target_hz", clock / (65_536 ** 2), clock / 2)
    duty = number(duty_percent, "duty_percent", 0, 100)
    # ARR=0 blocks the counter. CCR itself is also a 16-bit register.
    max_count = 65_535 if duty == 100 else 65_536
    best = (math.inf, 0, 0)
    for scale in range(1, 65_537):
        ideal = clock / (frequency * scale)
        if ideal < 1:
            break
        for count in {max(2, min(max_count, math.floor(ideal))),
                      max(2, min(max_count, math.ceil(ideal)))}:
            candidate = (abs(clock / (scale * count) - frequency), -count, scale)
            if candidate < best:
                best = candidate
        if best[0] == 0 and ideal < -best[1]:
            break
    error, count, scale = best
    count = -count
    compare = min(65_535, math.floor(count * duty / 100 + 0.5))
    return {"psc": scale - 1, "arr": count - 1, "ccr": compare, "counter_hz": clock / scale,
            "actual_hz": clock / (scale * count),
            "actual_duty_percent": 100 * compare / count, "frequency_error_percent": 100 * error / frequency,
            "high_time_us": 1_000_000 * compare * scale / clock, "mode": "edge-aligned up-counting PWM1 active high",
            "source": "RM0008 rev17 p.387; DS5319 table 4"}


def adc_plan(pclk2_hz, adc_divisor, sample_cycles, sample_hz, min_signal_hz, periods, buffer_budget_bytes):
    pclk = number(pclk2_hz, "pclk2_hz", 1, 72_000_000)
    divisor = number(adc_divisor, "adc_divisor")
    if divisor not in (2, 4, 6, 8):
        raise ValueError("adc_divisor must be 2, 4, 6 or 8")
    cycles = number(sample_cycles, "sample_cycles")
    if cycles not in (1.5, 7.5, 13.5, 28.5, 41.5, 55.5, 71.5, 239.5):
        raise ValueError("Unsupported STM32F103 ADC sample time")
    clk = pclk / divisor
    rate = number(sample_hz, "sample_hz", 1)
    minimum = number(min_signal_hz, "min_signal_hz", 0.001)
    window = number(periods, "periods", 1)
    budget = number(buffer_budget_bytes, "buffer_budget_bytes", 2, 20480)
    conversion = (cycles + 12.5) / clk
    samples = math.ceil(rate * window / minimum) + 1
    issues = []
    if clk > 14e6 or clk < 0.6e6:
        issues.append("ADCCLK is outside DS5319 ADC electrical-characteristics range")
    if conversion >= 1 / rate:
        issues.append("Conversion does not fit strictly within the trigger period")
    if samples > 65_535 or 2 * samples > budget:
        issues.append("One captured uint16 window exceeds the supplied buffer budget or DMA count")
    return {"ok": not issues, "issues": issues, "adc_clock_hz": clk, "conversion_us": 1e6 * conversion,
            "sample_interval_us": 1e6 / rate, "samples": samples, "one_window_bytes": 2 * samples,
            "worst_case_signal_hz": minimum, "assumptions": "one channel, 16-bit storage, one capture window",
            "source": "RM0008 rev17 p.224; DS5319 p.74"}


def divider_rc(vin_min_v, vin_max_v, r_top_ohm, r_bottom_ohm, adc_vref_v, cap_f=0, resistor_tolerance_percent=0, source_resistance_ohm=0):
    low = number(vin_min_v, "vin_min_v")
    high = number(vin_max_v, "vin_max_v", low)
    top = number(r_top_ohm, "r_top_ohm", 1e-9, 1e12)
    bottom = number(r_bottom_ohm, "r_bottom_ohm", 1e-9, 1e12)
    cap = number(cap_f, "cap_f", 0, 1)
    vref = number(adc_vref_v, "adc_vref_v", 2.4, 3.6)
    tol = number(resistor_tolerance_percent, "resistor_tolerance_percent", 0, 99) / 100
    source_resistance = number(source_resistance_ohm, "source_resistance_ohm", 0, 1e12)
    gain = bottom / (source_resistance + top + bottom)
    ratios = [b / (source_resistance + a + b) for a in (top * (1 - tol), top * (1 + tol))
              for b in (bottom * (1 - tol), bottom * (1 + tol))]
    extrema = [voltage * ratio for voltage in (low, high) for ratio in ratios]
    out_low, out_high = min(extrema), max(extrema)
    thevenin = (source_resistance + top) * bottom / (source_resistance + top + bottom)
    tau = thevenin * cap
    issues = []
    if out_low < 0 or out_high > vref:
        issues.append("Predicted divider range exceeds the ADC conversion range")
    return {"ok": not issues, "issues": issues, "nominal_ratio": gain, "adc_min_v": out_low, "adc_max_v": out_high,
            "nominal_thevenin_ohm": thevenin, "tau_s": tau, "nominal_cutoff_hz": 1 / (2 * math.pi * tau) if tau else None,
            "assumptions": "DC/low-frequency transfer, steady state, stated source resistance, unloaded divider, stated VREF",
            "verify": ["common ground", "source and load impedance", "scope voltage limits",
                       "ADC acquisition time with source impedance", "actual ADC reference and input extrema"]}


def topology(netlist):
    if netlist.get("kind") == "low-side-motor":
        return low_side_motor(netlist, number)
    vin, out, ground = (netlist[key] for key in ("source_node", "output_node", "reference_node"))
    if any(not isinstance(node, str) or not node.strip() for node in (vin, out, ground)) or len({vin, out, ground}) != 3:
        raise ValueError("Provide 3 distinct source/output/reference node names")
    components = netlist["components"]
    if not isinstance(components, list) or not 1 <= len(components) <= 3:
        raise ValueError("Expected 1 to 3 supported parts")
    if sum(part["kind"] == "R" for part in components) != 2 or any(part["kind"] == "OPAMP" for part in components):
        return analyze_linear(netlist, number)
    roles = {}
    for part in components:
        nodes = frozenset(part["nodes"])
        role = {("R", frozenset((vin, out))): "r_top_ohm",
                ("R", frozenset((out, ground))): "r_bottom_ohm",
                ("C", frozenset((out, ground))): "cap_f"}.get((part["kind"], nodes))
        if len(part["nodes"]) != 2 or role is None or role in roles:
            raise ValueError("Unsupported or duplicate branch; verify node connections")
        roles[role] = part["value_si"]
    if "r_top_ohm" not in roles or "r_bottom_ohm" not in roles:
        raise ValueError("Two resistor branches are required")
    result = divider_rc(netlist["vin_min_v"], netlist["vin_max_v"], adc_vref_v=netlist["adc_vref_v"],
                        resistor_tolerance_percent=netlist.get("resistor_tolerance_percent", 0),
                        source_resistance_ohm=netlist.get("source_resistance_ohm", 0), **roles)
    if "source_resistance_ohm" not in netlist:
        result["ok"] = False
        result["issues"].append("Source resistance is unspecified; results assume 0 ohm and require confirmation")
    result.update(topology="divider with shunt capacitor" if "cap_f" in roles else "resistive divider", nodes=netlist)
    return result


def adc_config(part, instance, group, trigger, trigger_register, ext_enabled,
               continuous, dma_enabled, claimed_extsel=None):
    if part.upper() != PROFILE["part"]:
        raise ValueError("Only STM32F103C8T6 is supported")
    if instance not in ("ADC1", "ADC2") or group not in ("regular", "injected"):
        raise ValueError("Expected ADC1/ADC2 and regular/injected")
    if any(type(value) is not bool for value in (ext_enabled, continuous, dma_enabled)):
        raise ValueError("ext_enabled, continuous and dma_enabled must be booleans")
    valid = PROFILE["adc_triggers"][group]
    issues = []
    if trigger not in valid:
        issues.append(f"{trigger} is not available for {instance} {group}")
    if trigger_register != "ADC_CR2":
        issues.append("EXTSEL/JEXTSEL are fields in ADC_CR2, not this register")
    if not ext_enabled:
        issues.append("External trigger enable is off")
    if continuous:
        issues.append("Continuous mode restarts conversions; each conversion is not individually timer-triggered")
    if dma_enabled and (instance != "ADC1" or group != "regular"):
        issues.append("No independent DMA request for this ADC/group in this supported single-ADC mode")
    expected_code = valid.index(trigger) if trigger in valid else None
    if claimed_extsel is not None and (type(claimed_extsel) is not int or claimed_extsel != expected_code):
        issues.append(f"Trigger selection code mismatch; expected {expected_code}")
    return {"ok": not issues, "issues": issues, "field": "EXTSEL" if group == "regular" else "JEXTSEL",
            "register": "ADC_CR2", "selection_code": expected_code,
            "dma_channel": "DMA1_CH1" if dma_enabled and instance == "ADC1" and group == "regular" else None,
            "scope": "single ADC, rising-edge external trigger; no dual ADC mode",
            "source": "RM0008 Rev17 pp.216,224-225,239-240,280"}


def resources(part, pins=(), adc=(), dma=(), timers=()):
    if part.upper() != PROFILE["part"]:
        raise ValueError("Only STM32F103C8T6 LQFP48 is supported")
    uses, problems = {}, []
    valid_pins = {f"{port}{i}" for port in ("PA", "PB") for i in range(16)} | {"PC13", "PC14", "PC15", "PD0", "PD1"}
    reserved = {"PA13", "PA14", "PA15", "PB3", "PB4", "PD0", "PD1", "PC14", "PC15"}

    def claim(resource, owner):
        if resource in uses:
            problems.append(f"{resource} claimed by {uses[resource]} and {owner}")
        else:
            uses[resource] = owner

    for row in pins:
        pin, function, owner = (row[key].upper() for key in ("pin", "function", "owner"))
        if pin not in valid_pins or pin in reserved:
            problems.append(f"{pin} unavailable in default debug/oscillator configuration")
        if function != "GPIO" and PROFILE["defaults"].get(function) != pin:
            problems.append(f"{function} is not mapped to {pin} in default LQFP48 map")
        claim(pin, owner)
    for row in adc:
        instance, group, trigger = (row[key] for key in ("instance", "group", "trigger"))
        if instance not in ("ADC1", "ADC2") or trigger not in PROFILE["adc_triggers"].get(group, ()):
            problems.append(f"Invalid trigger for {instance} {group}: {trigger}")
        claim(f"{instance}/{group}", row.get("owner", trigger))
    for row in dma:
        request, channel = row["request"], row["channel"]
        if request not in PROFILE["dma"] or PROFILE["dma"][request] != channel:
            problems.append(f"Unexpected DMA mapping: {request} -> {channel}")
        if isinstance(channel, str) and channel:
            claim(channel, row.get("owner", request))
    bases = {}
    for row in timers:
        timer = row["timer"]
        if timer not in ("TIM1", "TIM2", "TIM3", "TIM4"):
            problems.append(f"{timer} is absent on this MCU")
        channel, psc, arr = (row[key] for key in ("channel", "psc", "arr"))
        if any(type(x) is not int for x in (channel, psc, arr)) or not 1 <= channel <= 4 or not 0 <= psc <= 65535 or not 1 <= arr <= 65535:
            problems.append(f"Invalid {timer} channel or 16-bit PWM timebase")
        if timer in bases and bases[timer] != (psc, arr):
            problems.append(f"{timer} channels cannot use different PSC/ARR simultaneously")
        bases[timer] = (psc, arr)
        claim(f"{timer}/CH{channel}", row.get("owner", timer))
    return {"ok": not problems, "issues": problems, "claims": uses, "part": PROFILE["part"],
            "scope": "default GPIO alternate functions and debug/oscillator reservations; listed ADC, DMA and PWM claims",
            "sources": ["DS5319 table 5", "RM0008 rev17 tables 36, 43–46, 67–68 and figure 50"]}


def wave(samples, sample_hz, vref_v, bits=12):
    rs = number(sample_hz, "sample_hz", 1)
    vref = number(vref_v, "vref_v", 2.4, 3.6)
    if bits != 12 or not isinstance(samples, list) or not 16 <= len(samples) <= 65535:
        raise ValueError("Expected 16–65535 12-bit samples")
    if any(type(x) is not int or not 0 <= x <= 4095 for x in samples):
        raise ValueError("Samples must be unsigned 12-bit integers")
    lo, hi = min(samples), max(samples)
    signal_range = hi - lo
    result = {"mean_v": sum(samples) / len(samples) * vref / 4095,
              "sample_peak_to_peak_v": signal_range * vref / 4095, "frequency_hz": None,
              "crossings": 0, "clipping_possible": lo == 0 or hi == 4095}
    if signal_range < 8:
        return result
    mid, hysteresis = (hi + lo) / 2, signal_range / 16
    crossings, armed = [], False
    for index, current in enumerate(samples):
        if current <= mid - hysteresis:
            armed = True
        if index and armed and samples[index - 1] < mid <= current:
            prev = samples[index - 1]
            crossings.append(index - 1 + (mid - prev) / (current - prev))
            armed = False
    if len(crossings) >= 2:
        result["frequency_hz"] = rs / median(b - a for a, b in zip(crossings, crossings[1:]))
    result["crossings"] = len(crossings)
    result["limitations"] = "sample extrema are not interpolated; odd windows bias mean; no phase or precision certification"
    return result



def numeric(operator, a, b):
    lhs, rhs = Decimal(str(a)), Decimal(str(b))
    if not lhs.is_finite() or not rhs.is_finite():
        raise ValueError("Expected finite decimal operands")
    if operator == "add":
        value = lhs + rhs
    elif operator == "subtract":
        value = lhs - rhs
    elif operator == "multiply":
        value = lhs * rhs
    elif operator == "divide":
        if rhs == 0:
            raise ValueError("Division by zero")
        value = lhs / rhs
    else:
        raise ValueError("Expected add, subtract, multiply or divide")
    return {"value": str(value), "precision": 28, "unit": "inherits the caller's operands and operation"}


def signal_math(kind, first, second, third=None):
    if kind == "square-mean":
        low, high = number(first, "low_v"), number(second, "high_v")
        duty = number(third, "duty_percent", 0, 100) / 100
        if high < low:
            raise ValueError("high_v must be >= low_v")
        return {"mean_v": low + (high - low) * duty, "assumptions": "two ideal levels over one or more full periods"}
    if kind == "phase":
        delta_us = number(first, "delta_us")
        period_us = number(second, "period_us", 1e-12)
        fraction = delta_us / period_us
        return {"signed_deg": 360 * fraction, "period_fraction": fraction,
                "period_percent": 100 * fraction, "assumptions": "delta and period both in microseconds; phase is unwrapped"}
    raise ValueError("Expected square-mean or phase")


def alternative_review(candidates, shared_requests):
    """Inspect declared alternatives independently against known DMA and default pins."""
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 32 or not isinstance(shared_requests, list):
        raise ValueError("Expected 1–32 candidates and a list of shared DMA requests")
    aliases = {"ADC1_REG": "ADC1", "ADC1_REGULAR": "ADC1"}
    def canonical(name):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("DMA request must be a nonempty string")
        name = name.upper()
        return aliases.get(name, name)
    shared = [canonical(name) for name in shared_requests]
    shared_map = {name: PROFILE["dma"].get(name) for name in shared}
    results = []
    for row in candidates:
        request = canonical(row["request"])
        channel = PROFILE["dma"].get(request)
        expected_pin = PROFILE["defaults"].get(request)
        claimed_pin = row.get("default_pin")
        issues = []
        if channel is None:
            issues.append(f"Unknown DMA mapping for {request}")
        for name, used_channel in shared_map.items():
            if used_channel is None:
                issues.append(f"Unknown shared DMA mapping for {name}")
            elif channel is not None and channel == used_channel:
                issues.append(f"DMA conflict with {name} on {channel}")
        if claimed_pin is not None:
            if not isinstance(claimed_pin, str):
                raise ValueError("default_pin must be a string")
            if expected_pin is None:
                issues.append(f"Unknown default pin for {request}")
            elif claimed_pin.upper() != expected_pin:
                issues.append(f"Default pin mismatch: {claimed_pin} vs {expected_pin}")
        results.append({"request": request, "dma_channel": channel, "default_pin": expected_pin,
                        "issues": issues, "ok": not issues})
    return {"ok": all(row["ok"] for row in results), "alternatives": results, "shared_dma": shared_map,
            "limits": "Only supplied mappings are checked; pin availability, remaps, timing, behavior and feasibility remain unverified."}


def audit_claims(claims):
    """Check explicit structured claims, not arbitrary prose or actual resource availability."""
    if not isinstance(claims, list) or not 1 <= len(claims) <= 64:
        raise ValueError("claims must contain 1–64 objects")
    issues, checked, seen = [], [], {}
    for claim in claims:
        kind = claim["kind"]
        if kind == "dma":
            request = claim["request"].upper()
            request = {"ADC1_REG": "ADC1", "ADC1_REGULAR": "ADC1"}.get(request, request)
            actual = PROFILE["dma"].get(request)
            stated = claim["channel"].upper()
            key = (kind, request)
        elif kind == "timer-mms":
            timer, mode = claim["timer"].upper(), claim["mode"].lower()
            actual = quick_check("timer-mms", [timer, mode])["bits"]
            stated = claim["bits"]
            if not isinstance(stated, str) or not re.fullmatch(r"[01]{3}", stated):
                raise ValueError("MMS bits must be a three-character binary string")
            key = (kind, timer, mode)
        else:
            raise ValueError(f"Unsupported claim kind: {kind}")
        if key in seen and seen[key] != stated:
            issues.append(f"Contradictory claims for {key}: {seen[key]} vs {stated}")
        seen[key] = stated
        if actual is None:
            issues.append(f"Unresolved claim: {key}")
        elif actual != stated:
            issues.append(f"Incorrect claim {key}: stated {stated}, expected {actual}")
        checked.append({"key": list(key), "stated": stated, "reference": actual})
    return {"ok": not issues, "issues": issues, "checked": checked,
            "limits": "Only supplied claims are checked; prose omissions, task transcription, channel availability and hardware behavior are not verified."}


OPERATIONS = {"pwm": pwm, "adc-plan": adc_plan, "divider-rc": divider_rc, "topology": topology,
              "resources": resources, "adc-config": adc_config, "source-review": review_source, "wave": wave, "numeric": numeric, "signal-math": signal_math}
OPERATIONS["audit-claims"] = audit_claims
OPERATIONS["answer-review"] = lambda text: review_answer(text, PROFILE["dma"])
OPERATIONS["alternative-review"] = alternative_review


def quick_check(command, args):
    """Small, explicit argument interface: no shell-created JSON files required."""
    if command == "verify-timer-call":
        if len(args) != 5 or not re.fullmatch(r"[0-9a-f]{12}", args[0]):
            raise ValueError("Use verify-timer-call CALL_ID CLOCK_HZ PSC ARR ANSWER_UPDATE_HZ")
        call_id, clock, psc, arr, answer = args
        expected = quick_check("timer-period", [clock, psc, arr])
        claimed = number(answer, "answer_update_hz", 0)
        path = ROOT / "runs" / "bionic-calls" / (call_id + ".json")
        record = json.loads(path.read_text(encoding="utf-8"))
        issues = []
        if record.get("id") != call_id or record.get("exit_code") != 0:
            issues.append("Call ID mismatch or call did not complete successfully")
        if record.get("args") != ["timer-period", clock, psc, arr]:
            issues.append("Call parameters differ from the claimed problem parameters")
        result = json.loads(record.get("stdout", "{}"))
        actual = result.get("update_hz")
        if type(actual) not in (int, float) or not math.isfinite(actual):
            issues.append("Call returned no finite update_hz")
        elif not math.isclose(actual, claimed, rel_tol=1e-9, abs_tol=1e-9):
            issues.append("Claimed answer differs from tool output")
        if not math.isclose(expected["update_hz"], claimed, rel_tol=1e-9, abs_tol=1e-9):
            issues.append("Claimed answer differs from recomputation")
        return {"ok": not issues, "issues": issues, "call_id": call_id, "expected_args": [clock, psc, arr],
                "claimed_update_hz": claimed, "tool_update_hz": actual,
                "recomputed_update_hz": expected["update_hz"],
                "limits": "Checks only declared values and this ledger entry; original task, actual final response and session identity require independent comparison. Clock and configuration remain assumptions."}
    if command == "alternative-check":
        if not 2 <= len(args) <= 17:
            raise ValueError("Use alternative-check SHARED[,SHARED...] REQUEST[:DEFAULT_PIN] [...]")
        shared = args[0].split(",")
        candidates = []
        for arg in args[1:]:
            pieces = arg.split(":")
            if len(pieces) > 2 or not pieces[0] or (len(pieces) == 2 and not pieces[1]):
                raise ValueError("Candidate must be REQUEST or REQUEST:DEFAULT_PIN")
            row = {"request": pieces[0]}
            if len(pieces) == 2:
                row["default_pin"] = pieces[1]
            candidates.append(row)
        return alternative_review(candidates, shared)
    if command == "timer-period":
        if len(args) != 3 or any(not re.fullmatch(r"[0-9]+", arg) for arg in args):
            raise ValueError("Use timer-period CLOCK_HZ PSC ARR, as unsigned decimal integers")
        clock, psc, arr = map(int, args)
        if not 1 <= clock <= 72_000_000 or not 0 <= psc <= 65535 or not 1 <= arr <= 65535:
            raise ValueError("Invalid STM32F103 timer clock, prescaler or auto-reload")
        counter = clock / (psc + 1)
        update = counter / (arr + 1)
        return {"ok": True, "clock_hz": clock, "psc": psc, "arr": arr,
                "counts_per_period": arr + 1, "counter_hz": counter, "update_hz": update,
                "update_period_us": 1_000_000 / update,
                "limits": "Up-counting edge-aligned, uninterrupted periodic overflow with update enabled; verify clock tree, trigger events and configuration."}
    if command == "pin-check":
        if len(args) != 1:
            raise ValueError("Use pin-check FUNCTION (default mapping only)")
        function = args[0].upper()
        pin = PROFILE["defaults"].get(function)
        return {"ok": pin is not None, "function": function, "default_pin": pin,
                "source": "DS5319 Rev20 table 5; RM0008 AFIO remap tables",
                "limits": "Default mapping only; remapping, package, pin ownership and electrical connections require separate checks."}
    if command == "timer-mms":
        if len(args) != 2 or args[0].upper() not in ("TIM2", "TIM3", "TIM4"):
            raise ValueError("Use timer-mms TIM2|TIM3|TIM4 reset|enable|update|compare-pulse|oc1ref|oc2ref|oc3ref|oc4ref")
        modes = {"reset": 0, "enable": 1, "update": 2, "compare-pulse": 3,
                 "oc1ref": 4, "oc2ref": 5, "oc3ref": 6, "oc4ref": 7}
        mode = args[1].lower()
        if mode not in modes:
            raise ValueError("Unknown MMS mode")
        code = modes[mode]
        return {"ok": True, "timer": args[0].upper(), "mode": mode, "register": "TIMx_CR2",
                "field": "MMS[2:0]", "selection_code": code, "bits": f"{code:03b}",
                "source": "RM0008 Rev17 PDF p.405, section 15.4.2",
                "limits": "TIM2/3/4 only; event behavior and all downstream configuration still require checking"}
    if command == "dma-check":
        if not 1 <= len(args) <= 8:
            raise ValueError("Use dma-check REQUEST [REQUEST ...], at most 8")
        aliases = {"ADC1_REG": "ADC1", "ADC1_REGULAR": "ADC1"}
        requests = [aliases.get(arg.upper(), arg.upper()) for arg in args]
        if len(requests) != len(set(requests)):
            raise ValueError("Duplicate DMA request")
        rows = [{"request": x, "channel": PROFILE["dma"].get(x)} for x in requests]
        unknown = [x["request"] for x in rows if x["channel"] is None]
        conflicts = sorted({x["channel"] for x in rows if x["channel"] is not None and
                            sum(y["channel"] == x["channel"] for y in rows) > 1})
        return {"ok": not unknown and not conflicts, "mappings": rows, "unknown": unknown,
                "conflicting_channels": conflicts, "source": "RM0008 Rev17 PDF p.280 figure 50",
                "limits": "Only supplied requests checked; no inference about unlisted resources or timing."}
    if command == "trigger-check":
        if len(args) != 3:
            raise ValueError("Use trigger-check ADC1|ADC2 regular|injected TRIGGER")
        instance, group, trigger = args[0].upper(), args[1].lower(), args[2].upper()
        if instance not in ("ADC1", "ADC2") or group not in ("regular", "injected"):
            raise ValueError("Unsupported ADC instance or conversion group")
        options = PROFILE["adc_triggers"][group]
        return {"ok": trigger in options, "instance": instance, "group": group, "trigger": trigger,
                "selection_code": options.index(trigger) if trigger in options else None,
                "valid_triggers": options, "register": "ADC_CR2",
                "source": "RM0008 Rev17 PDF pp.224-225 tables 67-68",
                "limits": "Trigger mapping only; ADC setup, event generation and timing require separate checks."}
    raise ValueError("Unknown quick check")


def main():
    parser = argparse.ArgumentParser(description="Local STM32F103C8T6 knowledge and checks.")
    parser.add_argument("command", choices=["lookup", *OPERATIONS, "timer-mms", "dma-check", "trigger-check", "timer-period", "pin-check", "alternative-check", "verify-timer-call"])
    parser.add_argument("query", nargs="?")
    parser.add_argument("extra", nargs="*")
    parser.add_argument("--input", type=Path, help="UTF-8 JSON arguments for calculation/check")
    args = parser.parse_args()
    try:
        if args.command == "lookup":
            result = lookup(args.query or "")
        elif args.command in ("timer-mms", "dma-check", "trigger-check", "timer-period", "pin-check", "alternative-check", "verify-timer-call"):
            result = quick_check(args.command, ([args.query] if args.query else []) + args.extra)
        else:
            if args.input is None:
                raise ValueError("Pass --input <JSON file>")
            if args.input.stat().st_size > 4_000_000:
                raise ValueError("JSON file exceeds 4 MB")
            values = json.loads(args.input.read_text(encoding="utf-8-sig"))
            result = OPERATIONS[args.command](**values)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if result.get("ok", True) else 1
    except (ValueError, TypeError, KeyError, OSError, OverflowError, AttributeError, DecimalException) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
