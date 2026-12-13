import re


def review_answer(text, dma_map):
    """Flag a narrow set of literal assertions. No finding is not a passing verdict."""
    if not isinstance(text, str) or not text.strip() or len(text) > 200_000:
        raise ValueError("text must contain 1–200000 characters")
    findings, examined = [], []
    # Keep each match on one line and require an explicit association; prose is not a formal language.
    resource_pattern = r"\b(?:ADC[12](?:_REG(?:ULAR)?)?|TIM[1-4]_(?:CH[1-4]|UP|TRIG|COM)|USART[123]_(?:TX|RX)|SPI[12]_(?:TX|RX)|I2C[12]_(?:TX|RX))\b"
    dma_pattern = r"[^\n。；;]{0,35}?(?:DMA1(?:[_ ]?CH(?:ANNEL)?[_ ]?|\s*通道\s*|\s+)([1-7]))\b"
    aliases = {"ADC1_REG": "ADC1", "ADC1_REGULAR": "ADC1"}
    for match in re.finditer(resource_pattern, text, re.I):
        suffix = re.match(dma_pattern, text[match.end():], re.I)
        if not suffix or re.search(resource_pattern, suffix.group()[:suffix.group().upper().find('DMA1')], re.I):
            continue
        request = aliases.get(match.group().upper(), match.group().upper())
        actual = dma_map.get(request)
        stated = "DMA1_CH" + suffix.group(1)
        item = {"line": text.count("\n", 0, match.start()) + 1, "excerpt": match.group()+suffix.group(),
                "stated": stated, "reference": actual}
        examined.append(item)
        if actual and stated != actual:
            findings.append({**item, "kind": "possible_dma_mismatch"})
    mms_pattern = r"(?:MMS(?:\[2:0\])?\s*(?:=|:|：|为)\s*[`\s]*([01]{3})[^\n。；;]{0,35}?(?:Update|更新)|(?:Update|更新)[^\n。；;]{0,35}?MMS(?:\[2:0\])?\s*(?:=|:|：|为)\s*[`\s]*([01]{3}))"
    for match in re.finditer(mms_pattern, text, re.I):
        stated = match.group(1) or match.group(2)
        item = {"line": text.count("\n", 0, match.start()) + 1, "excerpt": match.group(),
                "stated": stated, "reference": "010"}
        examined.append(item)
        if stated != "010":
            findings.append({**item, "kind": "possible_update_mms_mismatch"})
    for match in re.finditer(r"\b(?:TIM_MasterConfigTypeDef|TIM_TRGO_Update|HAL_TIM_[A-Za-z0-9_]+)\b", text):
        findings.append({"line": text.count("\n", 0, match.start()) + 1, "excerpt": match.group(),
                         "kind": "possible_non_spl_symbol"})
    for pattern, kind in ((r"\bADC[12]?_CR1\b[^\n。；;]{0,45}\bCONT\b", "possible_adc_cont_register_mismatch"),
                          (r"\bADC[12]?_CR2\b[^\n。；;]{0,45}\bTS\s*\[4:0\]", "possible_adc_trigger_field_mismatch")):
        for match in re.finditer(pattern, text, re.I):
            findings.append({"line": text.count("\n", 0, match.start()) + 1, "excerpt": match.group(), "kind": kind})
    return {"ok": False, "status": "manual_review_required", "findings": findings, "examined": examined,
            "limits": "Heuristic flags can miss errors and misread negation, quotes, comparisons or unrelated formats. No finding is not a pass. Verify context, task requirements, sources and actual compilation."}
