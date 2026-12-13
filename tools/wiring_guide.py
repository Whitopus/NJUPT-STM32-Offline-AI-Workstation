import argparse
import json
import os
import re
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from file_io import write_text_atomic
from board_profile import load_board_profile
from user_sources import user_sources, raw_spl, legacy_bench
from c_source import active_c, int_literal, iter_calls, mask_c, object_macros, resolve_token, split_args

ADC1_DRIVER_CALLS = (
    "AdcSimple_(?:Init|InitCore|AddChannel|ReadRaw|ReadAvgRaw|ReadMv|"
    "ReadPinRaw|ReadPinMv|ReadPinMvAuto|ReadPinPct|ReadMultiPinMv|ReadVddaMv|ReadChipTempC10)"
)
PWM_PINS = {"TIM2": ("PA0", "PA1", "PA2", "PA3"), "TIM3": ("PA6", "PA7", "PB0", "PB1")}
# Reserved by the contest board/bench rather than by the MCU pin mux.
RESERVED_PINS = {"PB2", "PC13", "PC14", "PC15", *(f"PA{i}" for i in range(13, 16)), *(f"PB{i}" for i in range(3, 8))}
FT_ECHO_PINS = {"PA8", "PA11", "PA12", "PB10", "PB11", "PB12", "PB13", "PB14", "PB15"}


def _fmt_pin(port: str, pin: str) -> str:
    m_p = re.fullmatch(r"GPIO([A-G])", port.strip())
    m_n = re.fullmatch(r"GPIO_Pin_(\d+)", pin.strip())
    if m_p and m_n:
        return f"P{m_p.group(1)}{m_n.group(1)}"
    return f"{port}.{pin}"


def keymatrix_arrays(code: str, defs: dict[str, str]):
    """Keep each slot even if a port or pin cannot be resolved."""
    for m in re.finditer(r"\bKeyMatrixPin\s+(\w+)\s*\[[^\];]*\]\s*=\s*\{([^;]*)\}\s*;", code):
        entries = split_args(m[2])
        pins = []
        for entry in (entries + [""] * 4)[:4]:
            pair = split_args(entry[1:-1]) if entry.startswith("{") and entry.endswith("}") else []
            p = _fmt_pin(*(resolve_token(x, defs) for x in pair)) if len(pair) == 2 else ""
            pins.append(p if p and "." not in p else None)
        yield m[1], pins


def project_wiring(main_c: Path, *, divided_echo_pins: tuple[str, ...] = (), board_profile: dict | None = None) -> dict:
    return parse_wiring(user_sources(main_c), divided_echo_pins=divided_echo_pins, legacy=legacy_bench(main_c), board_profile=board_profile)


def parse_wiring(src: str, *, divided_echo_pins: tuple[str, ...] = (), legacy: frozenset[str] = frozenset(), board_profile: dict | None = None) -> dict:
    profile = board_profile if board_profile is not None else load_board_profile()
    code = active_c(src)
    clean = mask_c(code, literals=True)
    candidates = object_macros(code)
    defs = {name: value for name, value in object_macros(active_c(src, definite=True)).items()
            if candidates.get(name) == value}

    def pin(port: str, number: str) -> str:
        return _fmt_pin(resolve_token(port, defs), resolve_token(number, defs))

    def uses(names: str) -> bool:
        return next(iter_calls(clean, names), None) is not None

    items: list[dict] = []
    pin_owners: dict[str, list[str]] = {}
    confirmations: list[str] = []
    invalid: list[dict] = []

    def add_pin(pin_str: str, owner: str) -> None:
        if "." in pin_str:
            confirmations.append(f"{owner} 引脚未解析：{pin_str}")
            return
        owners = pin_owners.setdefault(pin_str, [])
        if owner not in owners:
            owners.append(owner)

    def add_timer(timer: str, owner: str) -> None:
        add_pin(f"{timer}(硬件定时器)", owner)

    capture = uses("Capture_Init")
    phase = uses("PhaseSync_Init")
    freqcap = uses("FreqCap_Init(?:Ex)?")

    # 1. 核心固定器件
    if uses("OledUi_Init|OLED_Init"):
        items.append({
            "device": "0.96寸白色 OLED (SSD1306)",
            "pins": {"SCL": "PB8", "SDA": "PB9", "VCC": "3.3V", "GND": "GND"},
            "guide": ("物理遮挡 PB3~PB7 且停用 TIM4，切勿在 PB3~PB7 插任何线。"
                      if profile.get("oled_blocks_pb5_pb7", True)
                      else "若采用杜邦线连接或学习板独立接口，请以实际板载原理图核对 PB8/PB9。"),
        })
        add_pin("PB8", "OLED_SCL")
        add_pin("PB9", "OLED_SDA")

    if uses("Serial_Init"):
        items.append({
            "device": "CH340 USB-TTL 串口",
            "pins": {"TX->RXD": "PA9", "RX<-TXD": "PA10", "GND": "GND", "VCC": "悬空不接"},
            "guide": "默认 115200 8N1；若调用 Serial_SetBaudRate，按实参设置监视器。只接 TX/RX/GND，核对 CH340 逻辑电平。",
        })
        add_pin("PA9", "USART1_TX")
        add_pin("PA10", "USART1_RX")

    if uses("SysDiag_HeartbeatInit"):
        items.append({
            "device": "板载心跳灯",
            "pins": {"LED": "PC13"},
            "guide": "板载自带，无需外接。",
        })
        add_pin("PC13", "SysDiag_LED")

    # 2. 独立按键
    for km in re.finditer(r"\bKey_InitChannel\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        ch_token = resolve_token(km.group(1), defs)
        ch = int_literal(ch_token)
        if ch is None:
            ch = ch_token
        p = pin(km.group(2), km.group(3))
        items.append({
            "device": f"独立按键 (CH{ch})",
            "pins": {"一端": p, "另一端": "GND"},
            "guide": "内部上拉，按下低电平。常见四脚轻触开关接对角两脚；型号不同时用通断档确认松开开路、按下导通。",
        })
        add_pin(p, f"Key_CH{ch}")

    # 3. 共阳/共阴 RGB LED
    for _, _, args in iter_calls(clean, "RgbLed_Init"):
        if len(args) != 7:
            continue
        pr, pg, pb = (pin(args[i], args[i + 1]) for i in (0, 2, 4))
        al = resolve_token(args[6], defs)
        level = int_literal(al)
        if level == 1:
            pol_tag = "正赛共阳 active_low=1U"
            com_v = "3.3V (共阳)"
            com_guide = "最长脚 COM 接 3.3V，低电平亮"
        elif level == 0:
            pol_tag = "共阴 active_low=0"
            com_v = "GND (共阴)"
            com_guide = "当前代码为共阴；正赛使用共阳 4 脚直插 RGB，先将 active_low 改为 1U，最长脚 COM 接 3.3V"
            confirmations.append("RGB 当前代码 active_low=0，正赛共阳须改为 1U 后接线")
        else:
            pol_tag = f"待确认 ({al})"
            com_v = pol_tag
            com_guide = f"核对 active_low={al}；正赛共阳固定用 1U，最长脚 COM 接 3.3V"
            confirmations.append(f"RGB COM 极性 {pol_tag}")
        items.append({
            "device": f"4脚直插 RGB LED ({pol_tag})",
            "pins": {"R": pr, "G": pg, "B": pb, ("GND" if level == 0 else "COM"): com_v},
            "guide": f"【防白灯变红铁律】{com_guide}，按实物料号或二极管档确认脚序；R/G/B 必须各自独立串 1 颗 220Ω~1kΩ 电阻！严禁只在 COM 串 1 颗电阻。",
        })
        add_pin(pr, "RGB_R")
        add_pin(pg, "RGB_G")
        add_pin(pb, "RGB_B")

    # 4. 蜂鸣器
    if uses("Buzzer_Init"):
        items.append({
            "device": "无源蜂鸣器模块",
            "pins": {"I/O": "PA6 (TIM3_CH1)", "VCC": "3.3V", "GND": "GND"},
            "guide": "支持音阶与 Buzzer_Beep；示波器/电机题冲突时需改 PA1。",
        })
        add_pin("PA6", "Buzzer_PWM")
        add_pin("TIM3(硬件定时器)", "Buzzer_Init(PA6/TIM3)")
    for _, _, args in iter_calls(clean, "Buzzer_InitPin"):
        if len(args) != 3:
            continue
        p = pin(*args[:2])
        items.append({
            "device": "无源蜂鸣器模块",
            "pins": {"I/O": p, "VCC": "3.3V", "GND": "GND"},
            "guide": "支持音阶与 Buzzer_Beep。",
        })
        add_pin(p, "Buzzer_PWM")
        timer = next((tim for tim, pins in PWM_PINS.items() if p in pins), None)
        if timer:
            add_timer(timer, f"Buzzer_InitPin({p}/{timer})")
        elif re.fullmatch(r"P[A-G]\d+", p):
            invalid.append({"pin": p, "owners": ["Buzzer_InitPin 不支持该 PWM 引脚"]})
    for bm in re.finditer(r"\bBuzzer_InitActiveLow\s*\(\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        p = pin(bm.group(1), bm.group(2))
        items.append({
            "device": "有源蜂鸣器模块 (低电平触发)",
            "pins": {"I/O": p, "VCC": "3.3V", "GND": "GND"},
            "guide": "仅开关鸣叫（无音阶），低电平响、高电平停。",
        })
        add_pin(p, "Buzzer_ActiveLow")

    # 5. DHT11
    for dm in re.finditer(r"\bDht11_Init\s*\(\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        p = pin(dm.group(1), dm.group(2))
        items.append({
            "device": "黑板 V225 3脚 DHT11 温湿度",
            "pins": {"D(DATA)": p, "V(VCC)": "3.3V", "G(GND)": "GND"},
            "guide": "【丝印陷阱】背面 G N D V 为4个单字母(G=地, N=空, D=数据, V=电源)，板载 R1 已上拉；上电首帧 ~1s 稳压显示 WAIT。",
        })
        add_pin(p, "DHT11_DATA")

    # 6. 4x4 矩阵键盘
    km_pins: dict[str, str] = {}
    for name, _, args in iter_calls(clean, "KeyMatrix_Set(?:Row|Col)Pin"):
        if len(args) != 3:
            continue
        rc = "R" if name == "KeyMatrix_SetRowPin" else "C"
        index = int_literal(resolve_token(args[0], defs))
        p = pin(args[1], args[2])
        if index is None:
            confirmations.append(f"KeyMatrix_{rc} 行列号待确认：{args[0]}")
            add_pin(p, f"KeyMatrix_{rc}[{args[0]}]")
            continue
        idx = index + 1
        km_pins[f"{rc}{idx}"] = p
        add_pin(p, f"KeyMatrix_{rc}{idx}")
    if uses("KeyMatrix_Init"):
        arrays = dict(keymatrix_arrays(clean, defs))
        for _, _, args in iter_calls(clean, "KeyMatrix_Init"):
            for tag, var in zip("RC", args):
                for i, p in enumerate(arrays.get(resolve_token(var, defs), [None] * 4), 1):
                    slot = f"{tag}{i}"
                    if p is None:
                        km_pins[slot] = "待确认"
                        confirmations.append(f"KeyMatrix_{slot} 引脚未解析：{var}[{i - 1}]")
                    else:
                        km_pins[slot] = p
                        add_pin(p, f"KeyMatrix_{slot}")
    if km_pins:
        ordered = {k: km_pins[k] for k in ("R1", "R2", "R3", "R4", "C1", "C2", "C3", "C4") if k in km_pins}
        items.append({
            "device": "蓝色 PCB MH 4x4 矩阵键盘 (8针)",
            "pins": ordered,
            "guide": "【朝向铁律】黄色排针朝上正放，从左到右 R1..R4 C1..C4；不接 VCC/GND。",
        })

    # 7. ADC / 编码器 / 超声波 / PWM / FreqCap / PhaseSync / Uart2
    if uses(ADC1_DRIVER_CALLS):
        add_pin("ADC1(硬件外设)", "AdcSimple")
    for am in re.finditer(r"\bAdcSimple_(?:Init|AddChannel|ReadPin\w+)\s*\(\s*([^,]+)\s*,\s*([^,)]+)", clean):
        p = pin(am.group(1), am.group(2))
        if not any(it["device"].startswith("ADC 模拟输入") and p in it["pins"].values() for it in items):
            items.append({
                "device": f"ADC 模拟输入 ({p})",
                "pins": {"信号": p, "耐压": "0~3.3V"},
                "guide": "3362P 电位器务必压实防悬空 50Hz 杂波，严禁超 3.3V。",
            })
            add_pin(p, "ADC1_IN")

    for em in re.finditer(r"\bEncoder_Init\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        pa = pin(em.group(1), em.group(2))
        pb = pin(em.group(3), em.group(4))
        items.append({
            "device": "EC11 旋转编码器",
            "pins": {"A相": pa, "B相": pb, "COM": "GND"},
            "guide": "内部上拉 EXTI 中断防漏步。",
        })
        add_pin(pa, "Encoder_A")
        add_pin(pb, "Encoder_B")

    for um in re.finditer(r"\bUltrasonic_Init\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        pt = pin(um.group(1), um.group(2))
        pe = pin(um.group(3), um.group(4))
        is_ft = pe in FT_ECHO_PINS
        echo_desc = (f"{pe} (5V 容忍 FT)" if is_ft else
                     f"{pe} (分压/电平转换后接入)" if pe in divided_echo_pins else
                     f"{pe} (非 5V 容忍，禁止直连)")
        items.append({
            "device": "HC-SR04 超声波模块",
            "pins": {"Trig": f"{pt} (接1kΩ下拉到GND)", "Echo": echo_desc, "VCC": "独立 5V", "GND": "共地"},
            "guide": "【丝印防呆】探头朝你、排针朝下从左到右：Vcc — Trig(Rx/SCL) — Echo(Tx/SDA) — Gnd（多模式丝印勿误当串口/I2C，默认GPIO测距）；5V与3.3V正极绝不相连，所有GND共地。",
        })
        add_pin(pt, "HC_SR04_Trig")
        add_pin(pe, "HC_SR04_Echo")
        if not is_ft and pe not in divided_echo_pins:
            invalid.append({"pin": pe, "owners": ["Echo 非 FT，需要实测确认分压或电平转换"]})

    for um in re.finditer(r"\bUltrasonic_InitCh\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\)", clean):
        ch = um.group(1).strip()
        pt = pin(um.group(2), um.group(3))
        pe = pin(um.group(4), um.group(5))
        is_ft = pe in FT_ECHO_PINS
        echo_desc = (f"{pe} (5V 容忍 FT)" if is_ft else
                     f"{pe} (分压/电平转换后接入)" if pe in divided_echo_pins else
                     f"{pe} (非 5V 容忍，禁止直连)")
        items.append({
            "device": f"HC-SR04 超声波探头 CH{ch}",
            "pins": {"Trig": f"{pt} (接1kΩ下拉到GND)", "Echo": echo_desc, "VCC": "独立 5V", "GND": "共地"},
            "guide": "【双探头防呆】两路Echo不能共用同号EXTI；正视左→右 Vcc-Trig-Echo-Gnd；5V与3.3V正极绝不相连。",
        })
        add_pin(pt, f"HC_SR04_CH{ch}_Trig")
        add_pin(pe, f"HC_SR04_CH{ch}_Echo")
        if not is_ft and pe not in divided_echo_pins:
            invalid.append({"pin": pe, "owners": [f"Echo CH{ch} 非 FT，需要实测确认分压或电平转换"]})

    for dm in re.finditer(r"\bCapture_ReadDcPinMv\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,", clean):
        p = pin(dm.group(1), dm.group(2))
        if capture and p == "PA4":
            continue
        if not any(it["device"].startswith("ADC 模拟输入") and p in it["pins"].values() for it in items):
            items.append({
                "device": f"ADC 分时直流输入 ({p})",
                "pins": {"信号": p, "耐压": "0~3.3V"},
                "guide": "示波器题分时安全直流通道，严禁超 3.3V。",
            })
            add_pin(p, "ADC1_DC_IN")

    for _, _, args in iter_calls(clean, "Capture_TrigConfig"):
        if len(args) != 6:
            continue
        port, mask = (resolve_token(a, defs) for a in args[4:])
        if any(v == "NULL" or int_literal(v) == 0 for v in (port, mask)):
            continue
        value = int_literal(mask)
        if value and 0 < value <= 0xFFFF and not (value & (value - 1)):
            mask = f"GPIO_Pin_{value.bit_length() - 1}"
        pulse = pin(port, mask)
        add_pin(pulse, "Capture_TrigConfig")
        items.append({"device": "Capture 触发输出", "pins": {"脉冲": pulse, "地": "GND"},
                      "guide": "推挽输出，接示波器探头并共地，禁止与信号源输出并接。"})

    for _, _, args in iter_calls(clean, "DMA_Init"):
        if len(args) == 2 and resolve_token(args[0], defs) == "DMA1_Channel1":
            add_pin("DMA1_CH1", "SPL DMA_Init")
    if capture:
        add_pin("DMA1_CH1", "Capture_Init")
        add_pin("PA4", "Capture_ADC")
        add_pin("ADC1(硬件外设)", "Capture_Init")
        add_pin("TIM3(硬件定时器)", "Capture_Init")
        if not phase and not any("PA4" in it["pins"].values() for it in items):
            items.append({
                "device": "示波器模拟信号输入 (Capture)",
                "pins": {"信号": "PA4 (ADC1_IN4, 0~3.3V)", "地": "GND (三者共地)"},
                "guide": "信号发生器 DG1032Z 务必先切 HighZ + 0~3.0V 再开 Output，入口建议串 1kΩ 保护电阻，信号源/单片机/示波器共地。",
            })

    if uses("DualCap_Init"):
        add_timer("TIM2", "DualCap")
        add_pin("PA0", "DualCap_A")
        add_pin("PA1", "DualCap_B")
        items.append({"device": "DualCap 双路输入捕获 (TIM2)", "pins": {"A/CH1": "PA0", "B/CH2": "PA1", "地": "GND"},
                      "guide": "双路信号发生器 HighZ 0~3.3V 共地，同频上升沿鉴相，B 滞后为正。"})
    if uses("PulseGen_Init"):
        add_timer("TIM3", "PulseGen")
        add_pin("PA6", "PulseGen_CH1")
        add_pin("DMA1_CH3", "PulseGen")
        items.append({"device": "PulseGen 脉冲输出 (TIM3_CH1 DMA1_CH3)", "pins": {"输出": "PA6", "地": "GND"},
                      "guide": "示波器测首末脉宽及个数，同步时另一通道接触发源，探头共地。"})
    if uses("WaveGen_InitPwmRc"):
        add_timer("TIM3", "WaveGen")
        add_pin("PA6", "WaveGen_PWM")
        items.append({"device": "WaveGen 波形输出 (TIM3_CH1 PWM+RC)", "pins": {"输出": "PA6 -> 二阶RC低通(1kΩ+10nF) -> 示波器", "地": "GND"},
                      "guide": "PA6 经二阶 RC 低通滤波后接示波器探头，与 MCU 共地。"})
    for _, _, args in iter_calls(clean, "WaveGen_InitSpiDac"):
        if len(args) >= 6:
            cs_p, sck_p, mosi_p = pin(*args[0:2]), pin(*args[2:4]), pin(*args[4:6])
            add_timer("TIM3", "WaveGen")
            add_pin(cs_p, "WaveGen_CS")
            add_pin(sck_p, "WaveGen_SCK")
            add_pin(mosi_p, "WaveGen_MOSI")
            items.append({"device": "WaveGen 外置 SPI DAC", "pins": {"CS": cs_p, "SCK": sck_p, "MOSI": mosi_p, "地": "GND"},
                          "guide": "3线软SPI接 MCP4921/TLC5615，VOUT 接示波器并共地。"})
    if freqcap or phase:
        add_timer("TIM1", "FreqCap" if freqcap else "PhaseSync")
    if freqcap:
        add_pin("PA8", "FreqCap_TIM1")
    if phase:
        add_pin("PA8", "PhaseSync_TIM1")
        add_pin("PA11", "PhaseSync_Out")
    if capture and phase:
        items.extend([
            {
                "device": "信号发生器（DG1032Z）",
                "pins": {"红夹子(信号)": "一分二并联 PA4（采波形）和 PA8（抓相位）", "黑夹子(地)": "GND"},
                "guide": "先关 Output，切 HighZ 并调好 0~3.0V，再开 Output。严禁负压或超 3.3V。",
            },
            {
                "device": "示波器（验收用）",
                "pins": {"CH1 探头": "PA4 或 PA8（输入原波）", "CH2 探头": "PA11（单片机跟随方波）", "两路探头地夹": "GND"},
                "guide": "信号源、单片机、示波器三者共地。在题面要求同频同相时，用两通道同时核对频率和相位。",
            },
        ])
    elif freqcap or phase:
        items.append({
            "device": "信号测量/相锁 (TIM1)",
            "pins": {"输入": "PA8 (0~3.3V)", "跟随输出": "PA11" if phase else "无"},
            "guide": "信号源 DG1032Z 务必切 HighZ + 0~3.3V 内。",
        })

    for name, _, args in iter_calls(clean, "Motor_Init|PwmOut_Init|Servo_Init|Breath_Init|Uart2_Init"):
        if name == "PwmOut_Init" and len(args) == 4:
            timer = resolve_token(args[1], defs)
            channel = int_literal(resolve_token(args[2], defs))
            if timer in PWM_PINS and channel is not None and 1 <= channel <= 4:
                out_pin = PWM_PINS[timer][channel - 1]
                add_timer(timer, f"PwmOut_CH{channel}({args[0]})")
                add_pin(out_pin, f"PwmOut({timer}_CH{channel}, {args[0]})")
                items.append({"device": "PWM 输出", "pins": {"信号": out_pin}, "guide": f"{timer}_CH{channel}，负载与板共地。"})
            elif timer in {"TIM1", "TIM4"} or (channel is not None and not 1 <= channel <= 4):
                invalid.append({"pin": timer, "owners": ["PwmOut_Init 不支持该定时器或通道"]})
            else:
                confirmations.append(f"PwmOut 定时器/通道未解析：{timer}/{args[2]}")
        elif name == "Motor_Init":
            add_pin("PA6", "Motor_TIM3_CH1")
            add_timer("TIM3", name)
            if len(args) == 5:
                p1, p2 = pin(*args[1:3]), pin(*args[3:5])
                add_pin(p1, "Motor_IN1")
                add_pin(p2, "Motor_IN2")
                items.append({"device": "直流电机驱动模块", "pins": {"PWM": "PA6", "IN1": p1, "IN2": p2},
                              "guide": "确认驱动额定电压/电流，独立电机供电且共地。"})
        elif name in {"Servo_Init", "Breath_Init"}:
            add_timer("TIM2", name)
            add_pin("PA0", name)
            guide = "核对舵机供电，信号地与 MCU 共地。" if name == "Servo_Init" else "LED 串限流电阻。"
            items.append({"device": "舵机" if name == "Servo_Init" else "呼吸灯", "pins": {"信号": "PA0"}, "guide": guide})
        elif name == "Uart2_Init":
            add_pin("PA2", "USART2_TX")
            add_pin("PA3", "USART2_RX")
            items.append({"device": "第二串口 (USART2)", "pins": {"TX": "PA2", "RX": "PA3"}, "guide": "按实参设置波特率；TX/RX 交叉、共地。"})

    missing = raw_spl(clean, defs, add_pin, add_timer, items, confirmations)
    reserved = RESERVED_PINS if profile.get("oled_blocks_pb5_pb7", True) else (RESERVED_PINS - {"PB5", "PB6", "PB7"})
    old_pins = legacy.intersection(pin_owners)
    if "TIM4" in legacy and "TIM4(硬件定时器)" in pin_owners:
        old_pins = old_pins | {"TIM4"}
    if old_pins:
        reserved = reserved - old_pins
        confirmations.append(f"旧 BENCH 明示 {'/'.join(sorted(old_pins))}，正赛 OLED 遮挡，禁止照搬。")
    if profile.get("oled_blocks_pb5_pb7", True) and "TIM4(硬件定时器)" in pin_owners and "TIM4" not in legacy:
        invalid.append({"pin": "TIM4", "owners": ["正赛 OLED 遮挡"]})
    conflicts = [
        {"pin": pin, "owners": owners}
        for pin, owners in sorted(pin_owners.items())
        if len(owners) > 1
    ]
    conflicts.extend({"pin": pin, "owners": owners + ["考场保留引脚"]}
                     for pin, owners in sorted(pin_owners.items()) if pin in reserved and not (pin == "PC13" and owners == ["SysDiag_LED"]))
    return {"items": items, "missing_gpio_clocks": missing, "conflicts": conflicts + invalid, "confirmations": list(dict.fromkeys(confirmations))}


def format_markdown(data: dict) -> str:
    lines = ["# 上板前保姆级实物接线单（由 User/ 用户源码自动生成）\n"]
    lines.append("> **通电前 3 秒防烧检查**：① OLED 遮挡区 `PB3~PB7` 留空；② `5V` 与 `3.3V` 正极绝不相连，所有 `GND` 共地；③ `CH340` 的 `VCC` 悬空。\n")
    for idx, it in enumerate(data["items"], 1):
        pin_str = " | ".join(f"`{k}={v}`" for k, v in it["pins"].items())
        lines.append(f"{idx}. **{it['device']}**：{pin_str}")
        lines.append(f"   - 注意：{it['guide']}")
    if data["conflicts"]:
        lines.append("\n## ⚠️ 检测到资源冲突或接线限制（处理后再通电）")
        for c in data["conflicts"]:
            lines.append(f"- **`{c['pin']}`**：{', '.join(c['owners'])}")
    else:
        lines.append("\n已识别的引脚及外设分配未见冲突。")
    for port in data.get("missing_gpio_clocks", []):
        lines.append(f"- **缺少时钟** RCC_APB2Periph_{port}")
    if data.get("confirmations"):
        lines.append("\n## 接线待确认")
        lines.extend(f"- {entry}" for entry in data["confirmations"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="从 User/main.c 提取已识别接线和资源。exit 1 为已识别冲突，待确认项另列；通电前核对实物。")
    parser.add_argument("target", help="工程目录或 User/main.c 路径")
    parser.add_argument("--out", default="", help="写入 Markdown；STM32_WIRING_CHECK_ONLY=1 时只检查并输出到终端")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--echo-divided", action="append", default=[], type=str.upper, metavar="PIN",
                        help="已实测经分压/电平转换后不超过 VDDA 的 Echo 引脚，可重复")
    parser.add_argument("--profile", default=None, help="可选板型配置文件路径（默认加载内置考场配置）")
    args = parser.parse_args()
    if args.json and args.out:
        parser.error("--json 和 --out 不能同时使用")

    if any(not re.fullmatch(r"P[AB](?:[0-9]|1[0-5])", pin) for pin in args.echo_divided):
        parser.error("--echo-divided 需要 PA0..PB15 形式的引脚名")

    p = Path(args.target)
    main_c = p if p.is_file() else p / "User" / "main.c"
    if not main_c.exists():
        print(f"未找到: {main_c}", file=sys.stderr)
        return 2

    try:
        profile = load_board_profile(args.profile)
        data = project_wiring(main_c, divided_echo_pins=tuple(args.echo_divided), board_profile=profile)
    except (OSError, UnicodeError) as error:
        print(f"读取接线源码失败：{error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        md = format_markdown(data)
        if args.out and os.environ.get("STM32_WIRING_CHECK_ONLY") != "1":
            try:
                target = Path(args.out)
                if target.suffix.lower() != ".md" or target.resolve() == main_c.resolve():
                    parser.error("--out 需要与输入不同的 .md 路径")
                write_text_atomic(target, md)
            except OSError as error:
                print(f"写入接线单失败：{error}", file=sys.stderr)
                return 2
            print(f"Generated: {args.out}")
        else:
            print(md)
    return 1 if data["conflicts"] else 0


if __name__ == "__main__":
    sys.exit(main())
