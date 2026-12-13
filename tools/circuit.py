import math


def analyze_linear(netlist, number):
    """Recognize only exact RC, follower, and two-resistor feedback networks."""
    vin, out, ref = (netlist[key] for key in ("source_node", "output_node", "reference_node"))
    parts = netlist["components"]
    opamps = [part for part in parts if part["kind"] == "OPAMP"]
    passive = {}
    for part in parts:
        if part["kind"] == "OPAMP":
            continue
        if part["kind"] not in {"R", "C"} or len(part["nodes"]) != 2 or len(set(part["nodes"])) != 2:
            raise ValueError("Unsupported branch")
        key = (part["kind"], frozenset(part["nodes"]))
        if key in passive:
            raise ValueError("Parallel components are not supported by this recognizer")
        passive[key] = number(part["value_si"], part["kind"], 1e-15, 1e12)

    if not opamps:
        def branch(kind, a, b):
            return passive.get((kind, frozenset((a, b))))
        if len(passive) != 2:
            raise ValueError("Supported first-order RC has exactly 2 passive parts")
        r, c = branch("R", vin, out), branch("C", out, ref)
        name = "RC low-pass"
        if r is None or c is None:
            r, c = branch("R", out, ref), branch("C", vin, out)
            name = "RC high-pass"
        if r is None or c is None:
            raise ValueError("Cannot recognize RC from these connections")
        tau = r * c
        frequency = number(netlist.get("frequency_hz", 0), "frequency_hz", 0)
        x = 2 * math.pi * frequency * tau
        gain = 1 / math.hypot(1, x) if name == "RC low-pass" else x / math.hypot(1, x)
        phase = -math.degrees(math.atan(x)) if name == "RC low-pass" else (math.degrees(math.atan2(1, x)) if x else None)
        return {"ok": True, "topology": name, "tau_s": tau, "cutoff_hz": 1 / (2 * math.pi * tau),
                "at_hz": frequency, "gain_v_per_v": gain, "phase_deg": phase,
                "assumptions": "ideal driver, linear passive parts, unloaded output; no absolute voltage/ADC guarantee"}

    if len(opamps) != 1:
        raise ValueError("Only single-op-amp circuits are supported")
    opamp = opamps[0]
    plus, minus, device_out = (opamp[key] for key in ("positive", "negative", "output"))
    if device_out != out:
        raise ValueError("Op-amp output must equal the named output node")
    resistors = {nodes: value for (kind, nodes), value in passive.items() if kind == "R"}
    if plus == vin and minus == out and not passive:
        name, gain = "voltage follower", 1.0
    elif len(resistors) == len(passive) == 2 and minus not in (vin, out, ref):
        feedback = resistors.get(frozenset((out, minus)))
        lower = resistors.get(frozenset(((ref if plus == vin else vin), minus)))
        if feedback is None or lower is None or plus not in (vin, ref):
            raise ValueError("Expected a complete resistive negative-feedback circuit")
        name = "non-inverting amplifier" if plus == vin else "inverting amplifier"
        gain = 1 + feedback / lower if plus == vin else -feedback / lower
    else:
        raise ValueError("Unrecognized op-amp network; verify polarity and feedback")
    lo = number(netlist["vin_min_v"], "vin_min_v")
    hi = number(netlist["vin_max_v"], "vin_max_v", lo)
    reference = number(netlist["reference_v"], "reference_v")
    cm_lo, cm_hi = (lo, hi) if plus == vin else (reference, reference)
    out_lo, out_hi = sorted(reference + gain * (value - reference) for value in (lo, hi))
    limits = opamp.get("limits")
    if limits is None:
        issues = ["Missing device common-mode and linear output limits for actual supply/load/temperature"]
    else:
        issues = []
        for prefix, low, high in (("input_cm", cm_lo, cm_hi), ("output_linear", out_lo, out_hi)):
            valid_low = number(limits[prefix + "_min_v"], prefix + "_min_v")
            valid_high = number(limits[prefix + "_max_v"], prefix + "_max_v", valid_low)
            if low < valid_low or high > valid_high:
                issues.append(f"Predicted {prefix} range exceeds provided limits")
    return {"ok": not issues, "topology": name, "gain_v_per_v": gain, "out_min_v": out_lo, "out_max_v": out_hi,
            "required_input_cm_min_v": cm_lo, "required_input_cm_max_v": cm_hi, "issues": issues,
            "verify": ["input and output limits for the design", "bandwidth, slew rate and stability with load"],
            "assumptions": "ideal linear negative-feedback model in steady state"}
def low_side_motor(netlist, number):
    motor, fet, diode = (netlist.get(name, {}) for name in ("motor", "fet", "diode"))
    issues = []
    required = [(motor, "supply"), (motor, "switched"), (fet, "drain"), (fet, "source"),
                (fet, "gate"), (diode, "anode"), (diode, "cathode")]
    for component, terminal in required:
        if not component.get(terminal):
            issues.append(f"Missing connection: {terminal}")
    if issues:
        return {"ok": False, "issues": issues}
    if not netlist.get("mcu_ground") or not netlist.get("supply_ground") or not (
        netlist["mcu_ground"] == netlist["supply_ground"] == fet["source"]
    ):
        issues.append("FET source, MCU reference and motor return need the same net")
    if motor["switched"] != fet["drain"] or motor["supply"] == motor["switched"]:
        issues.append("Motor must be between its positive rail and FET drain")
    if diode["anode"] != motor["switched"] or diode["cathode"] != motor["supply"]:
        issues.append("Flyback diode anode goes to the drain and cathode to the motor positive rail")
        if diode["anode"] == motor["supply"] and diode["cathode"] == fet["drain"]:
            issues.append("Potential low-resistance supply-to-ground path through reversed diode and conducting MOSFET; do not energize")
    if fet["gate"] in {motor["supply"], motor["switched"], fet["source"]}:
        issues.append("Gate net is shorted to a power or switching net")
    conditions = netlist.get("conditions", {})
    for label, component in (("MOSFET", fet), ("diode", diode)):
        if not component.get("part_number"):
            issues.append(f"Missing {label} part number; ratings cannot be verified")
    fields = ("gpio_voh_min_v", "gpio_voh_max_v", "fet_vgs_abs_max_v", "rdson_spec_vgs_v", "supply_max_v", "peak_vds_v",
              "fet_vds_rating_v", "stall_current_a", "fet_design_current_a",
              "diode_design_current_a", "diode_reverse_rating_v")
    for field in fields:
        if field not in conditions:
            issues.append(f"Missing electrical condition: {field}")
    if all(field in conditions for field in fields):
        value = {field:number(conditions[field], field, 0.000001) for field in fields}
        for threshold, available, label in (
            ("rdson_spec_vgs_v","gpio_voh_min_v","RDS(on) drive voltage"),
            ("gpio_voh_max_v","fet_vgs_abs_max_v","FET gate-source voltage"),
            ("peak_vds_v","fet_vds_rating_v","FET transient voltage"),
            ("stall_current_a","fet_design_current_a","FET current"),
            ("stall_current_a","diode_design_current_a","diode pulse current"),
            ("supply_max_v","diode_reverse_rating_v","diode reverse voltage")):
            if value[threshold] > value[available]:
                issues.append(f"Insufficient margin for {label}")
    return {"ok":not issues, "issues":issues, "topology":"low-side N-MOSFET with flyback",
            "paths":{"on":[motor["supply"],motor["switched"],fet["source"]]},
            "verify":["part-number ratings under actual current, temperature and supply",
                      "gate series resistor and default pull-down", "RDS(on) loss and thermal/SOA",
                      "actual current/overshoot on scope", "logic reference and return layout"]}
