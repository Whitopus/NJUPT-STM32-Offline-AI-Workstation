import re

def review_source(source, dynamic_period_name=None):
    findings=[]
    checks=(
        (r"\b(?:next|deadline|due)[A-Za-z0-9_]*\s*<=\s*(?:now|tick|time)[A-Za-z0-9_]*",
         "Direct unsigned deadline comparison may fail at wrap. For uint32_t: now=0xfffffff0 and deadline=0x00000010 mean deadline is 32 ticks in the future under the half-range assumption, yet deadline <= now is true. Verify actual types and scheduling policy."),
        (r"\b(?:now|tick|time)[A-Za-z0-9_]*\s*>=\s*(?:next|deadline|due)[A-Za-z0-9_]*",
         "Direct unsigned deadline comparison may fail at wrap. For uint32_t: now=0xfffffff0 and deadline=0x00000010 mean deadline is 32 ticks in the future under the half-range assumption, yet now >= deadline is true. Verify actual types and scheduling policy."),
        (r"\(\s*uint32_t\s*\)\s*\(\s*(?:next|deadline|due)[A-Za-z0-9_]*\s*-\s*(?:now|tick|time)[A-Za-z0-9_]*\s*\)\s*(?:>|<=)\s*0\b",
         "Unsigned deadline-minus-now compared with zero does not distinguish past from future across wrap. Example: now=0x20, deadline=0x10; the deadline is 16 ticks past, but (uint32_t)(deadline-now)>0 is true. Verify intended semantics and half-range assumptions."),
    )
    for pattern, note in checks:
        for match in re.finditer(pattern, source, re.IGNORECASE):
            findings.append({"line":source.count("\n",0,match.start())+1,"pattern":match.group(),"note":note})
    for match in re.finditer(r"\b(?:TIM_MasterConfigTypeDef|TIM_TRGO_Update|TIM_DIER_UEV|TIM_SetTIM4MasterSlaveMode|TIM_TriggerSelection_UpdateEvent|HAL_TIM_[A-Za-z0-9_]+)\b", source):
        findings.append({"line":source.count("\n",0,match.start())+1,"pattern":match.group(),
                         "note":"This symbol is not from the STM32F10x SPL interface checked here; verify the selected library and compile against its actual headers."})
    if dynamic_period_name:
        if not re.fullmatch(r"[A-Za-z_]\w*", dynamic_period_name):
            raise ValueError("Invalid C identifier")
        if not re.search(r"\b"+re.escape(dynamic_period_name)+r"\b",source):
            findings.append({"line":None,"pattern":dynamic_period_name,
                             "note":"Declared dynamic period is absent from this source; verify where the real configuration is used."})
    return {"ok":not findings,"findings":findings,
            "limits":"Pattern checks are warnings; comments, aliases, macro expansion, dynamic behavior and all code paths require review or executable tests."}
