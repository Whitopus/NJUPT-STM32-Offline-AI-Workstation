import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import new_delivery as nd  # noqa: E402
import start_exam as se  # noqa: E402
import wiring_guide as wg  # noqa: E402


class WorkflowCardsTests(unittest.TestCase):
    def _audit_case(self, source, arch="", spec=""):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "User").mkdir()
            (root / "User/main.c").write_text(source + "\n", encoding="utf-8")
            (root / "ARCH.md").write_text(arch, encoding="utf-8")
            (root / "TASK_SPEC.md").write_text(spec, encoding="utf-8")
            result = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools/stm32_hw_audit.py"), directory],
                                    capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertIn(result.returncode, (0, 1), result.stderr)
            self.assertFalse(result.stderr, result.stderr)
            return result.returncode, result.stdout

    def test_trigger_output_resources(self):
        trig = "Capture_TrigConfig(2048U,0U,20U,30U,%s);"
        for args in ("NULL,GPIO_Pin_8", "0,GPIO_Pin_8", "GPIOA,0U", "GPIOA,NULL"):
            self.assertFalse(wg.parse_wiring(trig % args)["items"])
        code = "#define PORT GPIOB\n#define P GPIO_Pin_12\n" + trig % "PORT,P"
        self.assertIn("PB12", wg.format_markdown(wg.parse_wiring(code)))
        self.assertEqual(self._audit_case(code)[0], 0)
        for pair, other in [
            ("GPIOA,GPIO_Pin_8", "PhaseSync_Init();"),
            ("GPIOB,GPIO_Pin_12", "Key_InitChannel(0,GPIOB,GPIO_Pin_12);"),
            ("GPIOB,GPIO_Pin_0", "RgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,1U);"),
            ("GPIOA,GPIO_Pin_4", "Capture_Init(72000000U);"),
            ("GPIOA,GPIO_Pin_5", "Capture_ReadDcPinMv(GPIOA,GPIO_Pin_5,8U,3300U,&mv);"),
            ("GPIOB,GPIO_Pin_12", "RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB,ENABLE);g.GPIO_Pin=GPIO_Pin_12;GPIO_Init(GPIOB,&g);"),
        ]:
            src = "void Test(void){" + other + trig % pair + "}"
            self.assertTrue(wg.parse_wiring(src)["conflicts"], src)
            self.assertIn("FAIL HW_DUPLICATE_PIN", self._audit_case(src)[1], src)

    def test_reserved_pins_aliases(self):
        import stm32_hw_audit as audit
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main.c"
            for port, i in (("B",2),("C",13),("C",14),("C",15),("A",7)):
                defs = f"#define PORT GPIO{port}\n#define PIN GPIO_Pin_{i}\n#define IDX (0U)\n"
                for call in (
                    "Key_InitChannel(0,PORT,PIN);", "KeyMatrix_SetRowPin(IDX,PORT,PIN);",
                    "KeyMatrix_SetColPin(IDX,PORT,PIN);", "Capture_TrigConfig(1,0,1,1,PORT,PIN);",
                    "KeyMatrixPin rows[4]={{PORT,PIN}};KeyMatrix_Init(rows,cols);",
                    f"RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIO{port},ENABLE);g.GPIO_Pin=PIN;GPIO_Init(PORT,&g);",
                ):
                    code = defs + "void Test(void){" + call + "}\n"
                    main.write_text(code, encoding="utf-8")
                    wiring = wg.parse_wiring(code)
                    self.assertEqual(bool(wiring["conflicts"]), port!="A", code)
                    self.assertEqual(bool(audit.audit_main_c(main)), port!="A", code)
                    if "SetRowPin" in call:
                        self.assertEqual(wiring["items"][0]["pins"]["R1"], f"P{port}{i}")
        self.assertFalse(wg.parse_wiring("SysDiag_HeartbeatInit();")["conflicts"])
        self.assertEqual(self._audit_case("SysDiag_HeartbeatInit();")[0], 0)
        self.assertEqual(self._audit_case("Key_InitChannel(0,GPIOB,GPIO_Pin_20);")[0], 0)

    def test_dynamic_keys_and_dual_echo(self):
        read = "Key_PollPressed(1U,now);"
        self.assertIn("FAIL HW_KEY_UNINIT_CHANNEL", self._audit_case(read)[1])
        self.assertEqual(self._audit_case("for(i=0;i<2;i++)Key_InitChannel(i,port[i],pins[i]);"+read)[0], 0)
        init = "Ultrasonic_Init(GPIOB,GPIO_Pin_13,GPIOB,GPIO_Pin_14);Ultrasonic_EnableExti();"
        ch1 = "Ultrasonic_InitCh(1U,GPIOB,GPIO_Pin_12,GPIOB,GPIO_Pin_15);"
        poll = "Ultrasonic_PollDualAltMm(now,60U,&ch,&mm);"
        for src, missing in [(init, "InitCh(1U"), (init+ch1, "EnableExtiCh(1U"),
                             (ch1+"Ultrasonic_EnableExtiCh(1);", "EnableExtiCh(0U")]:
            rc, out = self._audit_case(src+poll)
            self.assertEqual(rc, 1, out)
            self.assertIn("HW_ULTRASONIC_UNINIT_CH", out)
            self.assertIn(missing, out)
        self.assertEqual(self._audit_case(init+ch1+"Ultrasonic_EnableExtiCh(1);"+poll)[0], 0)

    def test_adc_dma_reservation(self):
        self.assertIn("FAIL HW_ADC2_DMA",self._audit_case("ADC_DMACmd(ADC2,ENABLE);")[1])
        self.assertEqual(self._audit_case("ADC_DMACmd(ADC1,ENABLE);ADC_DMACmd(ADC2,DISABLE);")[0], 0)
        code = "#define CH DMA1_Channel1\nCapture_Init(72000000U);DMA_Init(CH,&d);"
        self.assertIn("FAIL HW_DMA_CONFLICT: DMA1_CH1", self._audit_case(code)[1])
        self.assertTrue(wg.parse_wiring(code)["conflicts"])
        self.assertEqual(self._audit_case(code.replace("Channel1","Channel2"))[0], 0)

    def test_reversed_poll_and_rgb_cast_macro(self):
        head = "#define OK (1U)\n#define POLL Capture_Poll\n"
        for cond in ("1U == Capture_Poll(&s)", "OK == POLL(&s)", "Capture_Poll(&s)==OK"):
            for body in ("Capture_Start();", "{Capture_SetRate(20000);Capture_Start();}"):
                src = head + "void Test(void){if (" + cond + " && change) " + body + "}"
                self.assertIn("FAIL HW_CAPTURE_RESTART_BRANCH", self._audit_case(src)[1], src)
                safe = head + "void Test(void){if (ready && " + cond + ") " + body + "}"
                self.assertEqual(self._audit_case(safe)[0], 0, safe)
            src = head+"void Test(void){if("+cond+"){if(change)Capture_SetRate(20000);Capture_Start();}}"
            self.assertEqual(self._audit_case(src)[0],0)
        rgb = "#define ACTIVE_LOW ((uint8_t)0U)\nRgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,ACTIVE_LOW);"
        self.assertIn("FAIL HW_RGB_POLARITY_MISMATCH",self._audit_case(rgb)[1])
        self.assertEqual(self._audit_case(rgb.replace("0U","1U"))[0],0)

    def test_contest_polarity_and_key_contract(self):
        for file in ("CONTEST_PLAYBOOK.md","knowledge/contest/README.md"):
            text = (ROOT/file).read_text(encoding="utf-8")
            for marker in ("正赛共阳","PB0/PB1/PB10","COM=3.3V","低电平亮","active_low=1U","三色各串限流电阻"):
                self.assertIn(marker, text)
            self.assertNotIn("共阴", text)
        self.assertIn("PB2(BOOT1)",(ROOT/"CONTEST_PLAYBOOK.md").read_text(encoding="utf-8"))
        for modules in (nd.resolve_kit_modules("exam"), nd.ALL_KIT_MODULES):
            card = nd.build_kit_api_md(modules)
            self.assertIn("Key_PollPressed(ch, now)", card)
            self.assertIn("Key_PollEvent(ch, now, long_ms)", card)

    def test_capture_success_paths(self):
        rate = "Capture_SetRate(24000U);"
        both = rate + "Capture_Start();"
        gear = "if(change){" + both + "}"
        poll = "Capture_Poll(&s)==1U"
        cases = [
            ("if("+poll+"){if(s.max>=500U)return;"+both+"}", "FAIL"),
            ("if("+poll+"){if(!change){return;}"+both+"}", "FAIL"),
            ("st=Capture_Poll(&s); if(st!=1U)return; if(!change)return;"+both, "FAIL"),
            ("if("+poll+" && change){"+both+"}", "FAIL"),
            ("if(done()==1U){"+gear+"}", "FAIL"),
            ("switch(Capture_Poll(&s)){case 1U:"+gear+"break;default:break;}", "FAIL"),
            ("if("+poll+"){if(change){"+rate+"}ready=1U;}", "WARN"),
            ("if("+poll+"){if(change){"+rate+"}finished=1U;}", "WARN"),
            ("if("+poll+"){if(!change){Capture_Start();return;}"+both+"}", ""),
            ("if("+poll+" && change){"+both+"}else{Capture_Start();}", ""),
            ("if("+poll+"){if(change){"+rate+"}Capture_Start();}", ""),
        ]
        for body, level in cases:
            with self.subTest(body=body):
                code = "uint8_t done(void){return Capture_Poll(&s);}\nvoid Service(void){"+body+"}"
                if "ready=" in body:
                    code += "\nvoid Loop(void){Service();if(ready){ready=0U;Capture_Start();}}"
                rc, out = self._audit_case(code)
                self.assertEqual(rc, int(level == "FAIL"), out)
                if level:
                    self.assertIn(level + " HW_CAPTURE_RESTART_BRANCH", out)
                else:
                    self.assertNotIn("HW_CAPTURE_RESTART_BRANCH", out)

    def test_rgb_polarity_declarations(self):
        for arg, arch, spec, fail in [
            ("1U", nd.ARCH_TEMPLATE, "", False),
            ("0U", nd.ARCH_TEMPLATE, "", True),
            ("POL", nd.ARCH_TEMPLATE, "", True),
            ("(uint8_t)0U", nd.ARCH_TEMPLATE, "", True),
            ("((unsigned char)(POL))", "", "", True),
            ("(uint8_t)1U", "", "", False),
            ("0U", "RGB 固定共阴模块", "", False),
            ("0U", "", "题面指定 RGB 共阴", False),
            ("0U", nd.ARCH_TEMPLATE, "使用共阴 RGB LED", False),
            ("0U", "RGB 共阴", "题面指定 RGB 共阳", True),
            ("0U", "使用 MAX7219 共阴点阵", "", True),
            ("0U", "", "RGB 指示灯，MAX7219 共阴点阵", True),
            ("0U", "RGB 严禁共阴", "", True),
            ("0U", "", "禁止使用共阴 RGB", True),
            ("0U", "", "RGB 共阳或共阴", True),
        ]:
            with self.subTest(arg=arg, arch=arch, spec=spec):
                code = "#define POL (0U)\nvoid Init(void){RgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,"+arg+");}"
                rc, out = self._audit_case(code, arch, spec)
                self.assertEqual((rc, "FAIL HW_RGB_POLARITY_MISMATCH" in out), (int(fail), fail), out)

    def test_matrix_macro_positions(self):
        source = """#define PORT GPIOA
#define FIRST (GPIO_Pin_6)
#define ALIAS FIRST
static const KeyMatrixPin rows[4]={{PORT,ALIAS},{GPIOA,GPIO_Pin_1},{GPIOA,GPIO_Pin_2},{GPIOA,GPIO_Pin_3}};
static const KeyMatrixPin cols[4]={{GPIOB,GPIO_Pin_12},{GPIOB,GPIO_Pin_13},{GPIOB,GPIO_Pin_14},{GPIOB,GPIO_Pin_15}};
void Init(void){KeyMatrix_Init(rows,cols); Buzzer_Init(72000000U);}
"""
        for value, expected, rc in [("ALIAS", "PA6", 1), ("GPIO_Pin_0", "PA0", 0), ("PIN(1,2)", "待确认", 0)]:
            with self.subTest(value=value):
                code = source.replace("PORT,ALIAS", "PORT," + value)
                data = wg.parse_wiring(code)
                pins = next(d["pins"] for d in data["items"] if "R1" in d["pins"])
                self.assertEqual(list(pins.values()), [expected,"PA1","PA2","PA3","PB12","PB13","PB14","PB15"])
                self.assertEqual([x["pin"] for x in data["conflicts"]], ["PA6"] if rc else [])
                self.assertEqual(bool(data["confirmations"]), expected == "待确认")
                result, out = self._audit_case(code)
                self.assertEqual(result, rc, out)
                self.assertEqual("HW_DUPLICATE_PIN" in out, bool(rc))
                self.assertEqual("WARN HW_KEYMATRIX_PIN_UNKNOWN: KeyMatrix_R1" in out, expected == "待确认")

    def test_user_project_spl(self):
        import tempfile
        import stm32_hw_audit as hw
        with tempfile.TemporaryDirectory() as td:
            user = Path(td) / "User"
            other = user / "sub"
            other.mkdir(parents=True)
            main = user / "main.c"
            main.write_text('#include "board.h"\nvoid app(void) { Serial_Init(); }\n')
            (user / "stm32f10x_it.c").write_text("void irq(void){Servo_Init();}\n")
            (user / "board.h").write_text('#ifndef BOARD_H\n#define BOARD_H\n#include "pins.h"\n'
                                           'void Motor_Init(void);\n#define PORT GPIOA\n#endif\n')
            (user / "pins.h").write_text("#define IO (GPIO_Pin_0 | GPIO_Pin_1)\n#define CH TIM_Channel_1\n")
            (other / "signal.c").write_text('#include "board.h"\n' + """
void signal(void) {
    g.GPIO_Pin=IO; g.GPIO_Mode=GPIO_Mode_IPD; GPIO_Init(PORT,&g);
    TIM_TimeBaseInit(TIM2,&tb);
    ic.TIM_Channel=CH; TIM_ICInit(TIM2,&ic);
    ic.TIM_Channel=TIM_Channel_2; TIM_ICInit(TIM2,&ic);
    TIM_OC1Init(TIM3,&oc);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, DISABLE);
    /* RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE); */
#if 0
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    Capture_Init();
#endif
}
""")
            data = wg.project_wiring(main)
            self.assertFalse(data["conflicts"], data)
            self.assertEqual(data["missing_gpio_clocks"], ["GPIOA"])
            text = wg.format_markdown(data)
            for key in ("PA0", "PA1", "PA6", "TIM2_CH1", "TIM2_CH2", "TIM3_CH1", "信号发生器", "示波器"):
                self.assertIn(key, text)
            self.assertIn("HW_GPIO_CLOCK_MISSING", str(hw.audit_main_c(main)))
            clocks = user / "clocks.c"
            clocks.write_text("#define BUS (RCC_APB2Periph_GPIOB|RCC_APB2Periph_GPIOA)\n"
                              "void clocks(void){RCC_APB2PeriphClockCmd(BUS, ENABLE);}\n")
            self.assertEqual(hw.audit_main_c(main), [])
            with clocks.open("a") as f:
                f.write("void more(void){Servo_Init(); Capture_Init(); Serial_Printf(\"x\");}\n")
            fails = str(hw.audit_main_c(main))
            for key in ("HW_TIM2_CONFLICT", "HW_TIM3_CONFLICT", "HW_DUPLICATE_PIN", "HW_RAW_SERIAL_PRINTF"):
                self.assertIn(key, fails)

    def test_spl_raw_and_kit_conflicts(self):
        for code, expected in (
            ("PulseGen_Init(); Motor_Init();", "TIM3"),
            ("PulseGen_Init(); DMA_Init(DMA1_Channel3,&d);", "DMA1_CH3"),
            ("DualCap_Init(); Buzzer_InitPin(GPIOA,GPIO_Pin_1,72000000U);", "PA1"),
            ("DualCap_Init(); TIM_OC3Init(TIM2,&oc);", "TIM2"),
            ("DualCap_Init(); g.GPIO_Pin=GPIO_Pin_0;GPIO_Init(GPIOA,&g);", "PA0"),
            ("TIM_OC1Init(TIM1,&oc); FreqCap_Init();", "TIM1"),
            ("TIM_OC1Init(TIM4,&oc);", "TIM4"),
            ("TIM_OC1Init(TIM3,&oc); TIM_OC1Init(TIM3,&oc);", "PA6"),
        ):
            self.assertIn(expected, str(wg.parse_wiring(code)["conflicts"]), code)
        legal = wg.parse_wiring("DualCap_Init(); PulseGen_Init();")
        self.assertFalse(legal["conflicts"])
        self.assertIn("DMA1_CH3", wg.format_markdown(legal))
        unknown = wg.parse_wiring("GPIO_Init(GPIOA,&g);TIM_ICInit(TIM2,&ic);")
        self.assertEqual(len(unknown["confirmations"]), 2)

    def test_spl_aliases_indirect_and_remap(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "User"
            root.mkdir()
            for file, port in (("main", "GPIOA"), ("second", "GPIOB")):
                (root / (file + ".c")).write_text(
                    f"#define PORT {port}\nvoid f{file}(void){{g.GPIO_Pin=GPIO_Pin_0; GPIO_Init(PORT,&g);}}\n")
            data = wg.project_wiring(root / "main.c")
            self.assertEqual(data["missing_gpio_clocks"], ["GPIOA", "GPIOB"])
            self.assertFalse(data["conflicts"])
        indirect = wg.parse_wiring("i.TIM_Channel=TIM_Channel_2; i.TIM_ICSelection=TIM_ICSelection_IndirectTI;"
                                   "TIM_ICInit(TIM2,&i); TIM_OC2Init(TIM2,&o);")
        self.assertIn("TIM2", str(indirect["conflicts"]))
        self.assertIn("PA0", wg.format_markdown(indirect))
        remap = wg.parse_wiring("GPIO_PinRemapConfig(GPIO_PartialRemap_TIM3,ENABLE); TIM_OC1Init(TIM3,&o);")
        self.assertIn("重映射", str(remap["confirmations"]))
        self.assertNotIn("PA6", str(remap["items"]))

    def test_signal_kit_entry_and_vector(self):
        import tempfile
        import stm32_hw_audit as hw
        self.assertEqual(se.parse_extra_choices("11,12"), (False, ["dualcap", "pulsegen"]))
        self.assertEqual(nd.resolve_kit_modules("dualcap,pulsegen"), ["DualCap", "PulseGen"])
        api = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        for token in ("DualCap_Init", "PulseGen_Init", "OledUi_DrawSymbol6x8", "HoldGate_Update", "HexWindow_Feed"):
            self.assertIn(token, api)
        for marker in ("严禁翻读 System/*.c / Hardware/*.c", "默认不加", "非必要不新建"):
            self.assertIn(marker, nd.CARD_DO_MD)
        compact = subprocess.check_output([sys.executable, "-X", "utf8", str(ROOT / "tools/kit_card.py"),
                                           "dual", "pulse", "oled"], encoding="utf8")
        for token in ("DualCap_Read", "PulseGen_Burst", "OLED_SYM_TRI_RIGHT", "OLED_SYM_OHM"):
            self.assertIn(token, compact)
        with tempfile.TemporaryDirectory() as td:
            user = Path(td) / "User"
            user.mkdir()
            main = user / "main.c"
            main.write_text("void app(void){DualCap_Init();PulseGen_Init();}\n")
            it = user / "stm32f10x_it.c"
            it.write_text("void TIM2_IRQHandler(void){}\n")
            self.assertEqual(sum("HW_IRQ_ROUTE" in s for s in hw.audit_main_c(main)), 2)
            vectors = {"TIM2_IRQHandler": [("DualCap.h", "DualCap_IRQHandler")],
                       "DMA1_Channel3_IRQHandler": [("PulseGen.h", "PulseGen_DMA_IRQHandler")]}
            source = nd._merge_irq_transfers(it.read_text(), vectors)
            self.assertEqual(source, nd._merge_irq_transfers(source, vectors))
            it.write_text(source, encoding="utf8")
            self.assertEqual(hw.audit_main_c(main), [])

    def test_required_key_channels(self):
        for call in ("Key_PollPressed(K2,now)", "Key_PollEvent((uint8_t)K2,now,500U)",
                     "Key_PollRepeat((unsigned char)1,now,500,100)", "Key_IsDown(((uint8_t)0x01U))"):
            body = "#define K2 ((uint8_t)1U)\nvoid task(void){" + call + ";}\n"
            rc, msg = self._audit_case(body + "void init(void){Key_InitChannel(0,GPIOA,GPIO_Pin_7);}")
            self.assertEqual(rc, 1)
            self.assertIn("FAIL HW_KEY_UNINIT_CHANNEL: 通道 1", msg)
            self.assertEqual(self._audit_case(body + "void init(void){Key_InitChannel(K2,GPIOB,GPIO_Pin_11);}")[0], 0)
        self.assertEqual(self._audit_case("void f(void){ Key_IsDown(ch); /* Key_IsDown(1); */ }\n"
                                          '#if 0\nKey_PollPressed(2U,now);\n#endif\n')[0], 0)

    def test_required_ultrasonic_channels(self):
        init = "Ultrasonic_Init(GPIOB,GPIO_Pin_13,GPIOB,GPIO_Pin_14);"
        en = "Ultrasonic_EnableExti();"
        init1 = "Ultrasonic_InitCh((uint8_t)CH,GPIOB,GPIO_Pin_12,GPIOB,GPIO_Pin_11);"
        en1 = "Ultrasonic_EnableExtiCh(1U);"
        prefix = "#define IDX 1U\n#define CH (IDX)\n"
        read = "Ultrasonic_PollAsyncMedianMmCh(CH,now,&mm);"
        for code, missing in ((init + en + read, "Ultrasonic_InitCh(1U"),
                              (init + en + init1 + read, "Ultrasonic_EnableExtiCh(1U"),
                              (init1 + en1 + "Ultrasonic_PollAsyncMm(now,&mm);", "Ultrasonic_InitCh(0U"),
                              (init + en1 + "Ultrasonic_PollAsyncMmCh(0U,now,&mm);", "Ultrasonic_EnableExtiCh(0U"),
                              ("Ultrasonic_IsFreshCh(1,now,300);", "Ultrasonic_InitCh(1U")):
            rc, msg = self._audit_case(prefix + code)
            self.assertEqual(rc, 1)
            self.assertIn("FAIL HW_ULTRASONIC_UNINIT_CH", msg)
            self.assertIn(missing, msg)
        for code in (init + "Ultrasonic_IsFreshCh(0U,now,500U);",
                     init + en + "Ultrasonic_PollAsyncMmCh((uint8_t)0,now,&mm);",
                     init + en + init1 + en1 + read + "Ultrasonic_PollAsyncMm(now,&mm);",
                     init.replace("Init(", "InitCh(0U,") + "Ultrasonic_EnableExtiCh(0);Ultrasonic_PollAsyncMedianMm(now,&mm);"):
            rc, msg = self._audit_case(prefix + code)
            self.assertEqual(rc, 0, msg)

    def test_channel_audit_across_files(self):
        import tempfile
        import stm32_hw_audit as hw
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "User"
            root.mkdir()
            main = root / "main.c"
            main.write_text('#include "pins.h"\nvoid f(void){Key_PollPressed(K2,now);}\n')
            (root / "pins.h").write_text("#ifndef PINS_H\n#define PINS_H\n#define K2 (1U)\n#endif\n")
            init = "void init(void){Key_InitChannel((uint8_t)1,GPIOB,GPIO_Pin_11);}\n"
            (root / "stm32f10x_it.c").write_text(init)
            (root / "io.c").write_text("#if 0\n" + init + "#endif\n")
            self.assertIn("HW_KEY_UNINIT_CHANNEL", str(hw.audit_main_c(main)))
            (root / "io.c").write_text(init)
            self.assertEqual(hw.audit_main_c(main), [])

    def test_fast_layout_rules(self):
        for marker in ("必显项", "缺项禁出图", "0/8/16/24/32/40/48/56", "00分(x96,y0)",
                       "00秒(x96,y16)", "-10.0cm", "99分59秒", "双方案", "英文副标题"):
            self.assertIn(marker, nd.CARD_PLAN_MD)
        for marker in ("短唯一锚点", "Key_InitChannel", "last_sec"):
            self.assertIn(marker, nd.CARD_DO_MD)

    def test_context_budget_limits(self):
        kit_exam = nd.build_kit_api_md(nd.resolve_kit_modules("exam"))
        kit_all = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        self.assertLessEqual(len(nd.PROJECT_GUIDE_TEXT), 1100)
        self.assertLessEqual(len(kit_exam), 5800)
        self.assertLessEqual(len(kit_all), 7800)
        self.assertLessEqual(len(nd.CARD_PLAN_MD), 1320)
        self.assertLessEqual(len(nd.CARD_DO_MD), 1050)
        self.assertLessEqual(len(nd.CARD_FIX_MD), 750)

    def test_critical_pitfall_markers_preserved(self):
        kit_exam = nd.build_kit_api_md(nd.resolve_kit_modules("exam"))
        for marker in (
            "1 = 成功",
            "SET_PWM=",
            "DrawSplitBar",
            "DrawScrollBar",
            "DrawGlyphs16x16Ex",
            "Buzzer_InitPin",
            "PB0/PB1/PB10",
            "ReadPinRaw",
            "kit_card.py",
        ):
            self.assertIn(marker, kit_exam)

        kit_all = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        for marker in (
            "FreqCap_InitEx(72000000U, 500000U)",
            "Dht11_Poll",
            "Encoder_TakeIrqDelta",
        ):
            self.assertIn(marker, kit_all)

    def test_kit_card_cli(self):
        kit_py = ROOT / "tools" / "kit_card.py"
        r_list = subprocess.run([sys.executable, "-X", "utf8", str(kit_py), "--list"], capture_output=True, text=True)
        self.assertEqual(r_list.returncode, 0)
        self.assertIn("AdcSimple", r_list.stdout)

        r_q = subprocess.run([sys.executable, "-X", "utf8", str(kit_py), "adc", "oled", "cmd", "cap", "sync", "math"], capture_output=True, text=True)
        self.assertEqual(r_q.returncode, 0)
        self.assertIn("AdcSimple_ReadPinRaw", r_q.stdout)
        self.assertIn("OledUi_DrawSplitBar", r_q.stdout)
        self.assertIn("CmdParser_ParseKeyCsv", r_q.stdout)
        self.assertIn("Capture_ReadDcPinMv", r_q.stdout)
        self.assertIn("PhaseSync_SetMode", r_q.stdout)
        self.assertIn("MathKit_PidUpdate", r_q.stdout)

        r_bad = subprocess.run([sys.executable, "-X", "utf8", str(kit_py), "nonexistent_mod"], capture_output=True, text=True)
        self.assertEqual(r_bad.returncode, 1)

    def test_start_exam_parse_extra_choices(self):
        self.assertEqual(se.parse_extra_choices(""), (False, []))
        self.assertEqual(se.parse_extra_choices("min"), (False, []))
        self.assertEqual(se.parse_extra_choices("1,2"), (False, ["dht11", "encoder"]))
        self.assertEqual(se.parse_extra_choices("dht11, freqcap"), (False, ["dht11", "freqcap"]))
        self.assertEqual(se.parse_extra_choices("a"), (True, []))
        with self.assertRaises(ValueError):
            se.parse_extra_choices("99")

    def test_wiring_guide_on_mock04(self):
        mock04 = ROOT / "work" / "mock-exam-04"
        if mock04.exists():
            r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools" / "wiring_guide.py"), str(mock04), "--json"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            d = json.loads(r.stdout)
            self.assertEqual(d["conflicts"], [])
            devs = " ".join(it["device"] for it in d["items"])
            self.assertIn("DHT11", devs)
            self.assertIn("RGB LED", devs)
            self.assertIn("4x4 矩阵键盘", devs)

        bad_src = "Dht11_Init(GPIOB, GPIO_Pin_15);\nKeyMatrix_SetRowPin(3, GPIOB, GPIO_Pin_15);\n"
        bad = wg.parse_wiring(bad_src)
        self.assertTrue(any(c["pin"] == "PB15" for c in bad["conflicts"]))

        us_bad = wg.parse_wiring("Ultrasonic_Init(GPIOA, GPIO_Pin_4, GPIOA, GPIO_Pin_5);\n")
        self.assertTrue(any(c["pin"] == "PA5" for c in us_bad["conflicts"]))
        us_ok = wg.parse_wiring("Ultrasonic_Init(GPIOA, GPIO_Pin_5, GPIOB, GPIO_Pin_11);\n")
        self.assertEqual(us_ok["conflicts"], [])
        keys_ok = wg.parse_wiring("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nKey_InitChannel(1U, GPIOB, GPIO_Pin_11);\n")
        self.assertIn("对角两脚", keys_ok["items"][0]["guide"])

        dual_us = wg.parse_wiring("Ultrasonic_InitCh(0U, GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14);\nUltrasonic_InitCh(1U, GPIOB, GPIO_Pin_12, GPIOB, GPIO_Pin_11);\n")
        self.assertEqual(dual_us["conflicts"], [])

    def test_bionic_router_skill_and_auto_tools(self):
        skill = nd.BIONIC_ROUTER_SKILL_MD
        self.assertLessEqual(len(skill), 650)
        self.assertIn("name: stm32-contest-router", skill)
        for marker in (
            "PLAN",
            "DO",
            "FIX",
            "REWIRE",
            "gen_oled_icon.py",
            "gen_oled_font.py",
            "math_calc.py",
            "kit_card.py math",
            "kit_card.py cap sync",
        ):
            self.assertIn(marker, skill)
            self.assertIn(marker if marker not in ("PLAN", "DO", "FIX", "REWIRE") else "verify_step.py", nd.CARD_DO_MD)
        self.assertIn("WIRING.md", nd.CARD_DO_MD)
        self.assertIn("WIRING.md", nd.CARD_FIX_MD)
        self.assertIn("WIRING.md", nd.VERIFY_STEP_TEMPLATE)
        for doc in (nd.BIONIC_ROUTER_SKILL_MD, nd.CARD_PLAN_MD, nd.CARD_DO_MD, nd.CARD_FIX_MD):
            self.assertIn("pdf_lookup.py", doc)

    def test_uart_probe_and_passive_card(self):
        import uart_probe as up  # noqa: E402

        card = nd.CARD_UART_TEST_MD
        self.assertLessEqual(len(card), 650)
        for marker in ("SerialWeb串口调试.html", "uart_probe.py", "只读", "严禁修改", "能力边界"):
            self.assertIn(marker, card)
        for active_doc in (nd.BIONIC_ROUTER_SKILL_MD, nd.CARD_PLAN_MD, nd.CARD_DO_MD, nd.CARD_FIX_MD):
            self.assertNotIn("UART_TEST", active_doc)

        self.assertEqual(up.encode_payload("PING", "crlf"), b"PING\r\n")
        self.assertEqual(up.encode_payload("PING", "lf"), b"PING\n")
        self.assertEqual(up.encode_payload("PING", "none"), b"PING")
        self.assertEqual(up.parse_hex_bytes("AA 55 01"), b"\xaa\x55\x01")
        self.assertEqual(up.clamp_wait_ms(10), 50)
        self.assertEqual(up.clamp_wait_ms(99999), 5000)

        code, msg = up.classify_open_error(5, "COM5")
        self.assertEqual(code, 2)
        self.assertIn("[BUSY]", msg)
        self.assertIn("SerialWeb串口调试.html", msg)

        bt_only = [{"port": "COM3", "name": "蓝牙链接上的标准串行 (COM3)", "is_usb_ttl": False, "is_bluetooth": True}]
        with self.assertRaises(RuntimeError):
            up.pick_ch340_port(bt_only)
        with_ch340 = bt_only + [{"port": "COM5", "name": "USB-SERIAL CH340 (COM5)", "is_usb_ttl": True, "is_bluetooth": False}]
        self.assertEqual(up.pick_ch340_port(with_ch340), "COM5")

        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools" / "uart_probe.py"), "--list"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_generation_keeps_c89_and_respects_inactive_vectors(self):
        vector = {"USART2_IRQHandler": [("Uart2.h", "Uart2_IRQHandler")]}
        src = (
            '#if 0\n#include "Uart2.h"\n'
            'void USART2_IRQHandler(void) { Uart2_IRQHandler(); }\n'
            '#else\nvoid USART2_IRQHandler(void);\n'
            'void USART2_IRQHandler(void) { /* } */ unsigned status = 1; (void)status; }\n#endif\n'
        )
        patched = nd._merge_irq_transfers(src, vector)
        active = nd._strip_c_comments(patched)
        body = active[slice(*nd._find_c_func_body_span(active, "USART2_IRQHandler"))]
        self.assertRegex(body, r"unsigned status[^;]*;[^}]*Uart2_IRQHandler\(\);")
        self.assertEqual(active.count("Uart2_IRQHandler();"), 1)
        self.assertEqual(nd._merge_irq_transfers(patched, vector), patched)
        with self.assertRaisesRegex(RuntimeError, "条件"):
            nd._merge_irq_transfers("void USART2_IRQHandler(void) { if (0) Uart2_IRQHandler(); }", vector)

    def test_flashstore_reserves_real_keil_last_page(self):
        import xml.etree.ElementTree as ET

        project = ROOT / "templates" / "f103c8-spl" / "Project.uvprojx"
        tree = ET.parse(project)
        with self.assertRaisesRegex(ValueError, "覆盖 FlashStore"):
            nd.check_flashstore_layout(tree)
        nd.check_flashstore_layout(tree, reserve=True)
        nd.check_flashstore_layout(tree)
        self.assertEqual(tree.findtext(".//OnChipMemories/IROM/Size"), "0xFC00")
        self.assertEqual(tree.findtext(".//OnChipMemories/OCR_RVCT4/Size"), "0xFC00")
        tree.find(".//LDads/useFile").text = "1"
        with self.assertRaisesRegex(ValueError, "非常规"):
            nd.check_flashstore_layout(tree)

    def test_wiring_aliases_and_read_only_legacy_output(self):
        import os
        import tempfile

        src = """
#define TIMER TIM3
#define TIMER_ALIAS (TIMER)
#define PIN_A GPIO_Pin_4
#define POL_BASE (0U)
#define POL POL_BASE
#if 0
    Servo_Init(72000000U);
#endif
Capture_Init(72000000U);
PwmOut_Init(&p, TIMER_ALIAS, 2U, 72000000U);
RgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,(POL));
"""
        data = wg.parse_wiring(src)
        self.assertIn("GND (共阴)", str(data["items"]))
        self.assertTrue(any("TIM3" in conflict["pin"] for conflict in data["conflicts"]))
        self.assertNotIn("舵机", str(data["items"]))
        mixed = wg.parse_wiring("Buzzer_InitPin(GPIOA, GPIO_Pin_1, 72000000U); Servo_Init(72000000U);")
        self.assertTrue(any("TIM2" in conflict["pin"] for conflict in mixed["conflicts"]))
        echo = "Ultrasonic_Init(GPIOB, GPIO_Pin_13, GPIOA, GPIO_Pin_5);"
        self.assertEqual(wg.parse_wiring(echo, divided_echo_pins=("PA5",))["conflicts"], [])
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "main.c"
            source.write_text("void init(void) { OledUi_Init(); }", encoding="utf-8")
            target = Path(temp) / "WIRING.md"
            target.write_bytes(b"preexisting reference")
            result = subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "tools" / "wiring_guide.py"),
                 str(source), "--out", str(target)],
                capture_output=True, encoding="utf-8",
                env={**os.environ, "STM32_WIRING_CHECK_ONLY": "1"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("PB8", result.stdout)
            self.assertEqual(target.read_bytes(), b"preexisting reference")

    def test_scope_named_entry_is_noninteractive(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        argv = ["start_exam.py", "--name", "entry-check", "--mode", "scope", "--extras", "min", "--skip-check"]
        with patch.object(sys, "argv", argv), patch.object(se.subprocess, "run") as run, \
                patch("builtins.input", side_effect=AssertionError("unexpected interactive input")), redirect_stdout(StringIO()):
            run.return_value.returncode = 0
            self.assertEqual(se.main(), 0)
            self.assertEqual(run.call_count, 1)
            self.assertIn("exam,mathkit", run.call_args.args[0])
        self.assertIn("STM32 READY", nd.SKELETON_MAIN_C)
        self.assertNotIn("TIM4", nd.SKELETON_MAIN_C)

    def test_exam_materials_and_combined_scope_wiring(self):
        import tempfile
        from unittest.mock import patch

        self.assertIn("--emit-font User/PlanFonts.h", nd.CARD_PLAN_MD)
        self.assertIn("阶段卡在工程根目录 ./cards/，不在 .agents/ 下", nd.BIONIC_ROUTER_SKILL_MD)
        self.assertIn("严禁翻读 System/*.c / Hardware/*.c", nd.CARD_FIX_MD)
        for text in (nd.PROJECT_GUIDE_TEXT, nd.CARD_DO_MD):
            self.assertIn("禁调 Python 沙盒", text)
            self.assertIn("禁加 tail", text)
            self.assertIn("勿改 ARCH.md", text)
        for text in (nd.CARD_PLAN_MD, nd.ARCH_TEMPLATE, nd.build_kit_api_md(nd.EXAM_KIT_PRESET)):
            self.assertIn("共阳", text)
            self.assertIn("active_low=1U", text)
        rgb_pos = wg.parse_wiring("RgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,1U);")
        self.assertIn("3.3V (共阳)", str(rgb_pos["items"]))
        self.assertEqual(rgb_pos["confirmations"], [])
        with tempfile.TemporaryDirectory(prefix="考场 开题-") as temp:
            with patch.object(nd, "WS_ROOT", Path(temp)), patch.object(sys, "argv", ["new_delivery.py", "stage-test"]):
                self.assertEqual(nd.main(), 0)
            proj = Path(temp) / "work" / "stage-test"
            for name in ("Objects", "Listings", "DebugConfig", "RTE"):
                self.assertTrue((proj / name).is_dir())
                self.assertEqual(list((proj / name).iterdir()), [])

        data = wg.parse_wiring("Capture_Init(72000000U); PhaseSync_Init();")
        self.assertEqual(data["conflicts"], [])
        sheet = wg.format_markdown(data)
        for marker in ("一分二并联 PA4", "PA8（抓相位）", "HighZ", "0~3.0V", "CH1 探头", "CH2 探头=PA11", "两路探头地夹=GND"):
            self.assertIn(marker, sheet)

    def test_new_verifier_reports_build_failure_even_without_a_log(self):
        import contextlib
        import io
        import tempfile
        from unittest.mock import patch
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as temp:
            env = {"__file__": str(Path(temp) / "work" / "candidate" / "verify_step.py")}
            exec(compile(nd.VERIFY_STEP_TEMPLATE.replace("__NAME__", "candidate"), "verify_step.py", "exec"), env)
            results = [SimpleNamespace(stdout='{"ok":true,"errors":0,"warnings":0,"log":"missing.log","failure":"首个编译失败"}',
                                       stderr="", returncode=2),
                       SimpleNamespace(stdout="", stderr="", returncode=0),
                       SimpleNamespace(stdout="", stderr="", returncode=0)]
            output = io.StringIO()
            with patch.object(subprocess, "run", side_effect=results), contextlib.redirect_stdout(output):
                self.assertEqual(env["main"](), 1)
            self.assertIn("首个编译失败", output.getvalue())

    def test_v33_golden_fixes_and_sample_layout(self):
        import tempfile
        import oled_preview as op  # noqa: E402

        compile(nd.VERIFY_STEP_TEMPLATE, "verify_step.py", "exec")
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
            tf.write(nd.OLED_LAYOUT_SAMPLE_JSON)
            tmp_json = tf.name
        try:
            r = subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "tools" / "oled_preview.py"), tmp_json, "--strict"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("errors=0 warnings=0", r.stdout)
        finally:
            Path(tmp_json).unlink(missing_ok=True)

        cap_wiring = wg.parse_wiring("Capture_Init(72000000U);\n")
        self.assertIn("PA4", str(cap_wiring["items"]))

        c_src = 'OledUi_DrawSmallStrFmt(0U, 48U, 0U, "VPP=%u.%02uV AVG=%u.%02uV", (unsigned)(vpp_d2 / 100U), (unsigned)(vpp_d2 % 100U), (unsigned)(avg_d2 / 100U), (unsigned)(avg_d2 % 100U));\n'
        c_rep = op.audit_oled_source(c_src)
        self.assertEqual(c_rep["errors"], [])
        self.assertEqual(c_rep["warnings"], [])

        kit_all = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        self.assertIn("WAVE_SQUARE", kit_all)
        self.assertIn("NoCase", kit_all)
        self.assertIn("SoftTimer", nd.CARD_DO_MD)
        self.assertIn("BeginFrame", nd.CARD_DO_MD)

    def test_e_round_kit_card_and_anti_pitfall_markers(self):
        kit_py = ROOT / "tools" / "kit_card.py"
        r_7 = subprocess.run(
            [sys.executable, "-X", "utf8", str(kit_py), "Ultrasonic", "CmdParser", "Buzzer", "RgbLed", "TaskFrame", "SerialFmt", "MathKit"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(r_7.returncode, 0, r_7.stderr)
        self.assertLess(len(r_7.stdout), 18500)

        r_buzz = subprocess.run(
            [sys.executable, "-X", "utf8", str(kit_py), "Buzzer"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertIn("/*", r_buzz.stdout)

        r_full = subprocess.run(
            [sys.executable, "-X", "utf8", str(kit_py), "--full", "Ultrasonic"],
            capture_output=True, text=True, encoding="utf-8",
        )
        r_cmp = subprocess.run(
            [sys.executable, "-X", "utf8", str(kit_py), "Ultrasonic"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertGreater(len(r_full.stdout), len(r_cmp.stdout))

        r_tpl = subprocess.run(
            [sys.executable, "-X", "utf8", str(kit_py), "serial", "bogus_mod", "tick"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(r_tpl.returncode, 0)
        self.assertIn("Serial_Init", r_tpl.stdout)
        self.assertIn("Tick_GetMs", r_tpl.stdout)
        self.assertIn("bogus_mod", r_tpl.stderr)

        kit_all = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        for marker in ("纯软PWM", "严禁套", "PA8=", "每周期", "saw_dir", "stm32f10x_it.c"):
            self.assertIn(marker, kit_all)
        self.assertIn("HW_AUDIT exit=0", nd.CARD_DO_MD)
        self.assertIn("System/*.c", nd.CARD_FIX_MD)
        self.assertIn("%f", nd.PROJECT_GUIDE_TEXT)
        self.assertIn("write_file", nd.CARD_DO_MD)
        self.assertIn("PB10", kit_all)
        self.assertIn("英文词", nd.CARD_PLAN_MD)

    def test_2026_round_fixes(self):
        self.assertIn("keil_warnings", nd.VERIFY_STEP_TEMPLATE)
        kit_all = nd.build_kit_api_md(nd.ALL_KIT_MODULES)
        for marker in ("PA4(ADC1_IN4)", "mv/1000", "EqualsNoCase", "period_ms"):
            self.assertIn(marker, kit_all)
        self.assertIn("严禁手动创建或编辑 `WIRING.md`", nd.CARD_DO_MD)
        self.assertIn("kit_card.py", nd.CARD_FIX_MD)
        self.assertIn("PB8=SCL", nd.CARD_PLAN_MD)

    def test_codex_final_closure_fixes(self):
        import tempfile
        import shutil

        # 1. wiring_guide: Capture+AdcSimple(PA5) 报 ADC1 冲突, Capture+Motor 报 TIM3 冲突, RGB 极性三态
        c_adc = wg.parse_wiring("Capture_Init(72000000U);\nAdcSimple_Init(GPIOA, GPIO_Pin_5);\n")
        self.assertTrue(any("ADC1" in c["pin"] for c in c_adc["conflicts"]))
        c_mot = wg.parse_wiring("Capture_Init(72000000U);\nMotor_Init(72000000U);\n")
        self.assertTrue(any("TIM3" in c["pin"] for c in c_mot["conflicts"]))
        rgb_ca = wg.parse_wiring("#define RGB_ACTIVE_LOW 0U\nRgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,RGB_ACTIVE_LOW);\n")
        self.assertIn("GND (共阴)", str(rgb_ca["items"]))
        rgb_unk = wg.parse_wiring("RgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,dyn_pol);\n")
        self.assertIn("待确认 (dyn_pol)", str(rgb_unk["items"]))

        # 2. new_delivery.patch_new_project_base: DrawLine 变量紧凑声明变体加宽
        tmp = Path(tempfile.mkdtemp(prefix="nd_closure_"))
        try:
            (tmp / "Hardware").mkdir(parents=True)
            (tmp / "System").mkdir(parents=True)
            (tmp / "User").mkdir(parents=True)
            (tmp / "Hardware" / "OLED_GFX.c").write_text(
                '#include "Config.h"\nstatic uint8_t OLED_GFX_Buffer[8][128];\n'
                'void OLED_GFX_Init(void)\n{\n\tOLED_GFX_Clear();\n}\n'
                'void OLED_GFX_DrawLine(int16_t X0, int16_t Y0, int16_t X1, int16_t Y1, uint8_t Dotted)\n{\n'
                '\tint16_t Dx,Dy,Sx,Sy,Error,DoubleError;\n'
                '\tDx = (X1 >= X0) ? X1 - X0 : X0 - X1;\n\tDy = (Y1 >= Y0) ? Y1 - Y0 : Y0 - Y1;\n}\n'
                'void OLED_GFX_SendPage(uint8_t Page)\n{\n\tif (Page >= 8)\n\t{\n\t\treturn;\n\t}\n'
                '\tfor (i = 0; i < 128; i ++)\n\t{\n\t\tOLED_GFX_SendByte(OLED_GFX_Buffer[Page][i]);\n\t}\n\tOLED_GFX_I2C_Stop();\n}\n',
                encoding="utf-8",
            )
            nd.patch_new_project_base(tmp)
            gfx_out = (tmp / "Hardware" / "OLED_GFX.c").read_text(encoding="utf-8")
            self.assertIn("int32_t Dx,Dy,Sx,Sy,Error,DoubleError;", gfx_out)

            # 3. new_delivery.install_kit: 已有部分 EXTI 向量时逐向量补齐且不重复
            shutil.copy2(ROOT / "templates" / "f103c8-spl" / "Project.uvprojx", tmp / "Project.uvprojx")
            (tmp / "User" / "stm32f10x_it.c").write_text(
                '#include "stm32f10x_it.h"\n#include "Serial.h"\n'
                'void EXTI0_IRQHandler(void)\n{\n    Ultrasonic_OnExtiIrq();\n}\n',
                encoding="utf-8",
            )
            nd.install_kit(tmp, ["Ultrasonic", "Encoder"])
            it_out = (tmp / "User" / "stm32f10x_it.c").read_text(encoding="utf-8")
            for vec in ("EXTI0_IRQHandler", "EXTI1_IRQHandler", "EXTI2_IRQHandler", "EXTI3_IRQHandler", "EXTI4_IRQHandler", "EXTI9_5_IRQHandler", "EXTI15_10_IRQHandler"):
                self.assertEqual(it_out.count(f"void {vec}(void)"), 1)
            self.assertEqual(it_out.count("Ultrasonic_OnExtiIrq();"), 7)
            self.assertEqual(it_out.count("Encoder_OnExtiIrq();"), 7)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        # 4. oled_preview: split_bar 含中文报错
        import oled_preview as op  # noqa: E402
        _, rep = op.render_page({"name": "P0", "items": [{"type": "split_bar", "left": "频率", "right": "100Hz"}]})
        self.assertTrue(any("split_bar" in e and "非ASCII" in e for e in rep["errors"]))

        # 5. PLAN 6 维抠题清单与 --list-presets marker 检查
        for marker in ("逐字抠题 6 核对", "--list-presets", "常驻/跨页", "时基联动与重按"):
            self.assertIn(marker, nd.CARD_PLAN_MD)

        # 6. Codex 终审 5 处反例回归锁死
        c_pwm = wg.parse_wiring("Capture_Init(72000000U);\nPwmOut_Init(&pwm, TIM3, 2U, 72000000U);\n")
        self.assertTrue(any("TIM3" in c["pin"] for c in c_pwm["conflicts"]))
        c_vdda = wg.parse_wiring("Capture_Init(72000000U);\nAdcSimple_ReadVddaMv();\n")
        self.assertTrue(any("ADC1" in c["pin"] for c in c_vdda["conflicts"]))
        rgb_expr = wg.parse_wiring("#define POL 1U - 1U\nRgbLed_Init(GPIOB,GPIO_Pin_0,GPIOB,GPIO_Pin_1,GPIOB,GPIO_Pin_10,POL);\n")
        self.assertIn("待确认 (POL)", str(rgb_expr["items"]))

        tmp2 = Path(tempfile.mkdtemp(prefix="nd_closure2_"))
        try:
            (tmp2 / "Hardware").mkdir(parents=True)
            (tmp2 / "System").mkdir(parents=True)
            (tmp2 / "User").mkdir(parents=True)
            (tmp2 / "Hardware" / "OLED_GFX.c").write_text(
                '#include "Config.h"\nstatic uint8_t OLED_GFX_Buffer[8][128];\n'
                'void OLED_GFX_Init(void)\n{\n\tOLED_GFX_Clear();\n}\n'
                'void OLED_GFX_SendPage(uint8_t Page)\n{\n\tif (Page >= 8)\n\t{\n\t\treturn;\n\t}\n'
                '\tfor (i = 0; i < 128; i ++)\n\t{\n\t\tOLED_GFX_SendByte(OLED_GFX_Buffer[Page][i]);\n\t}\n\tOLED_GFX_I2C_Stop();\n}\n'
                'void OLED_GFX_DrawLine(int16_t X0, int16_t Y0, int16_t X1, int16_t Y1, uint8_t Dotted)\n{\n'
                '\tint16_t Dx, Dy, Sx, Sy, Error, DoubleError;\n'
                '\tDx = (X1 >= X0) ? X1 - X0 : X0 - X1;\n\tDy = (Y1 >= Y0) ? Y1 - Y0 : Y0 - Y1;\n  }\n',
                encoding="utf-8",
            )
            nd.patch_new_project_base(tmp2)
            self.assertIn("int32_t Dx, Dy, Sx, Sy, Error, DoubleError;", (tmp2 / "Hardware" / "OLED_GFX.c").read_text(encoding="utf-8"))

            shutil.copy2(ROOT / "templates" / "f103c8-spl" / "Project.uvprojx", tmp2 / "Project.uvprojx")
            (tmp2 / "User" / "stm32f10x_it.c").write_text(
                '#include "stm32f10x_it.h"\n#include "Serial.h"\n'
                'void EXTI0_IRQHandler(void);\n'
                'void EXTI0_IRQHandler(void)\n{\n    /* Encoder_OnExtiIrq(); */\n}\n',
                encoding="utf-8",
            )
            nd.install_kit(tmp2, ["Ultrasonic", "Encoder"])
            it2 = (tmp2 / "User" / "stm32f10x_it.c").read_text(encoding="utf-8")
            clean2 = nd._strip_c_comments(it2)
            self.assertEqual(clean2.count("Encoder_OnExtiIrq();"), 7)
            self.assertEqual(clean2.count("Ultrasonic_OnExtiIrq();"), 7)
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)

    def test_forbidden_boot1_and_osc_matrix_pins(self):
        rc, out = self._audit_case("void Init(void){Key_InitChannel(0U, GPIOB, GPIO_Pin_2);}")
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL HW_FORBIDDEN_BOOT1_PIN", out)

        rc_km_pb2, out_km_pb2 = self._audit_case(
            "static const KeyMatrixPin rows[4]={{GPIOB,GPIO_Pin_2},{GPIOA,GPIO_Pin_1},{GPIOA,GPIO_Pin_2},{GPIOA,GPIO_Pin_3}};\n"
            "static const KeyMatrixPin cols[4]={{GPIOB,GPIO_Pin_12},{GPIOB,GPIO_Pin_13},{GPIOB,GPIO_Pin_14},{GPIOB,GPIO_Pin_15}};\n"
            "void Init(void){KeyMatrix_Init(rows,cols);}"
        )
        self.assertEqual(rc_km_pb2, 1, out_km_pb2)
        self.assertIn("FAIL HW_FORBIDDEN_BOOT1_PIN", out_km_pb2)

        rc_km_pc14, out_km_pc14 = self._audit_case(
            "static const KeyMatrixPin rows[4]={{GPIOC,GPIO_Pin_14},{GPIOA,GPIO_Pin_1},{GPIOA,GPIO_Pin_2},{GPIOA,GPIO_Pin_3}};\n"
            "static const KeyMatrixPin cols[4]={{GPIOB,GPIO_Pin_12},{GPIOB,GPIO_Pin_13},{GPIOB,GPIO_Pin_14},{GPIOB,GPIO_Pin_15}};\n"
            "void Init(void){KeyMatrix_Init(rows,cols);}"
        )
        self.assertEqual(rc_km_pc14, 1, out_km_pc14)
        self.assertIn("FAIL HW_FORBIDDEN_OSC_PIN", out_km_pc14)

        rc_ok, out_ok = self._audit_case("void Init(void){Key_InitChannel(0U, GPIOB, GPIO_Pin_11);}")
        self.assertEqual(rc_ok, 0, out_ok)

    def test_wavegen_and_missing_periph(self):
        self.assertEqual(se.parse_extra_choices("13"), (False, ["wavegen"]))
        self.assertEqual(nd.resolve_kit_modules("wavegen"), ["WaveGen"])
        card = subprocess.check_output([sys.executable, "-X", "utf8", str(ROOT / "tools/kit_card.py"), "wave", "dac"], encoding="utf8")
        self.assertIn("WaveGen_InitPwmRc", card)
        self.assertIn("WaveGen_InitSpiDac", card)

        for bad in ("DAC_Init(DAC_Channel_1, &d);", "TIM_Cmd(TIM6, ENABLE);", "ADC_Cmd(ADC3, ENABLE);"):
            rc, out = self._audit_case(f"void f(void){{{bad}}}")
            self.assertEqual(rc, 1, out)
            self.assertIn("FAIL HW_MCU_MISSING_PERIPH", out)

        rc_str, out_str = self._audit_case('void f(void){Serial_SendString("DAC TIM6");}')
        self.assertEqual(rc_str, 0, out_str)

        rc_conf, out_conf = self._audit_case("void f(void){WaveGen_InitPwmRc(72000000U,3300U); Capture_Init(72000000U);}")
        self.assertEqual(rc_conf, 1, out_conf)
        self.assertIn("TIM3", out_conf)

        w_pwm = wg.parse_wiring("WaveGen_InitPwmRc(72000000U, 3300U);")
        self.assertIn("PA6", wg.format_markdown(w_pwm))
        w_spi = wg.parse_wiring("WaveGen_InitSpiDac(GPIOB, GPIO_Pin_12, GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14, 0U, 3300U);")
        self.assertIn("PB12", wg.format_markdown(w_spi))


if __name__ == "__main__":
    unittest.main(verbosity=2)
