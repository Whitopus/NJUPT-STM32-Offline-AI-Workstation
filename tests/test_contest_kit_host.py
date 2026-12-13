import json
import subprocess
import sys
import tempfile
from pathlib import Path
from test_radar_host import ROOT, compile_cases

KIT_DIR = ROOT / "modules" / "contest-kit"


def run_cmdparser_tests() -> dict:
    header = "#define HOST_TEST 1\n" + (KIT_DIR / "CmdParser.h").read_text(encoding="utf-8")
    source = (KIT_DIR / "CmdParser.c").read_text(encoding="utf-8").replace('#include "CmdParser.h"', "")
    program = header + "\n" + source + """
#include <string.h>
int main(int argc, char **argv)
{
    CmdParser p;
    char line[48];
    uint8_t r;
    const char *s;
    size_t i;

    if (argc != 2) return 2;
    CmdParser_Init(&p);

    if (!strcmp(argv[1], "crlf")) {
        s = "Task01\\r\\n";
        for (i = 0; i < strlen(s); i++) {
            r = CmdParser_FeedByteAt(&p, (uint8_t)s[i], 100U, line, sizeof(line));
            if (s[i] == '\\r') {
                if (r != CMD_FEED_LINE || strcmp(line, "Task01") != 0) return 1;
            }
        }
        return 0;
    }
    if (!strcmp(argv[1], "idle_ok")) {
        s = "SBQ";
        for (i = 0; i < strlen(s); i++) {
            r = CmdParser_FeedByteAt(&p, (uint8_t)s[i], 1000U + (uint32_t)i, line, sizeof(line));
            if (r != CMD_FEED_NONE) return 1;
        }
        if (CmdParser_PollIdle(&p, 1021U, 20U, line, sizeof(line)) != CMD_FEED_NONE) return 1;
        r = CmdParser_PollIdle(&p, 1022U, 20U, line, sizeof(line));
        if (r != CMD_FEED_LINE || strcmp(line, "SBQ") != 0) return 1;
        if (CmdParser_PollIdle(&p, 1050U, 20U, line, sizeof(line)) != CMD_FEED_NONE) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "idle_err_recover")) {
        for (i = 0; i < 60; i++) {
            CmdParser_FeedByteAt(&p, (uint8_t)'A', 200U, line, sizeof(line));
        }
        if (CmdParser_PollIdle(&p, 219U, 20U, line, sizeof(line)) != CMD_FEED_NONE) return 1;
        if (CmdParser_PollIdle(&p, 220U, 20U, line, sizeof(line)) != CMD_FEED_ERR_FRAME) return 1;
        CmdParser_FeedByteAt(&p, (uint8_t)'O', 300U, line, sizeof(line));
        CmdParser_FeedByteAt(&p, (uint8_t)'K', 301U, line, sizeof(line));
        if (CmdParser_PollIdle(&p, 321U, 20U, line, sizeof(line)) != CMD_FEED_LINE || strcmp(line, "OK") != 0) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "int_and_keyint")) {
        int32_t v = 0;
        if (!CmdParser_ParseInt("0", -10, 10, &v) || v != 0) return 1;
        if (!CmdParser_ParseInt("-50", -100, 100, &v) || v != -50) return 1;
        if (!CmdParser_ParseInt("+120", -200, 200, &v) || v != 120) return 1;
        if (!CmdParser_ParseInt("-2147483648", (int32_t)(-2147483647L - 1L), 2147483647L, &v) || v != (int32_t)(-2147483647L - 1L)) return 1;
        if (CmdParser_ParseInt("12a", 0, 100, &v)) return 1;
        if (!CmdParser_ParseKeyInt("  speed=-50  ", "SPEED=", -100, 100, &v) || v != -50) return 1;
        if (CmdParser_ParseKeyInt("SPEED=-101", "SPEED=", -100, 100, &v)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "fixed_point")) {
        int32_t v = 0;
        if (!CmdParser_ParseFixed("25.5", 1U, 0, 1000, &v) || v != 255) return 1;
        if (!CmdParser_ParseFixed("25", 1U, 0, 1000, &v) || v != 250) return 1;
        if (!CmdParser_ParseFixed("-3.2", 1U, -100, 100, &v) || v != -32) return 1;
        if (!CmdParser_ParseFixed("1.65", 2U, 0, 500, &v) || v != 165) return 1;
        if (!CmdParser_ParseFixed("1.6", 2U, 0, 500, &v) || v != 160) return 1;
        if (CmdParser_ParseFixed("1.234", 2U, 0, 5000, &v)) return 1;
        if (CmdParser_ParseFixed(".", 1U, -100, 100, &v)) return 1;
        if (CmdParser_ParseFixed("-.", 1U, -100, 100, &v)) return 1;
        if (CmdParser_ParseFixed("1.2.3", 2U, 0, 500, &v)) return 1;
        if (!CmdParser_ParseKeyFixed("th=25.5 ", "TH=", 1U, 50, 1000, &v) || v != 255) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "csv_and_colon")) {
        int32_t vals[3] = {0, 0, 0};
        if (!CmdParser_ParseKeyCsv("SET=1000,50,-5", "SET=", ',', vals, 3U)) return 1;
        if (vals[0] != 1000 || vals[1] != 50 || vals[2] != -5) return 1;
        if (!CmdParser_ParseKeyCsv("TIME=12:30:05", "TIME=", ':', vals, 3U)) return 1;
        if (vals[0] != 12 || vals[1] != 30 || vals[2] != 5) return 1;
        if (CmdParser_ParseKeyCsv("SET=10,,5", "SET=", ',', vals, 3U)) return 1;
        if (CmdParser_ParseKeyCsv("SET=10,5", "SET=", ',', vals, 3U)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "trim_and_nocase")) {
        char buf[32] = "  Hello\t ";
        uint32_t uv = 0U;
        if (CmdParser_Trim(buf) != 5U || strcmp(buf, "Hello") != 0) return 1;
        if (!CmdParser_EqualsNoCase("ping", "PING") || CmdParser_EqualsNoCase("ping", "pong")) return 1;
        if (!CmdParser_StartsWithNoCase("th=25", "TH=")) return 1;
        if (!CmdParser_ParseKeyValNoCase("  th=25\t", "TH=", 5U, 100U, &uv) || uv != 25U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "hex_frame")) {
        HexFrameParser hp;
        uint8_t src[3] = {0x11U, 0x00U, 0x22U};
        uint8_t frame[16];
        uint8_t flen;
        uint8_t out[16];
        uint8_t olen = 0U;
        uint8_t got = 0U;
        HexFrame_Init(&hp, 0xAAU, 0x55U, 0U, HEX_CHECK_SUM8, 1U, 0x0DU);
        flen = HexFrame_Build(&hp, src, 3U, frame, sizeof(frame));
        if (flen != 8U) return 1;
        HexFrame_FeedByte(&hp, 0xAAU, 10U, 50U, out, sizeof(out), &olen);
        for (i = 0U; i < flen; i++) {
            if (HexFrame_FeedByte(&hp, frame[i], 10U + (uint32_t)i, 50U, out, sizeof(out), &olen)) got = 1U;
        }
        if (!got || olen != 3U || memcmp(out, src, 3U) != 0) return 1;

        frame[4] ^= 0xFFU;
        got = 0U;
        for (i = 0U; i < flen; i++) {
            if (HexFrame_FeedByte(&hp, frame[i], 100U + (uint32_t)i, 50U, out, sizeof(out), &olen)) got = 1U;
        }
        if (got) return 1;
        frame[4] ^= 0xFFU;

        HexFrame_FeedByte(&hp, 0xAAU, 200U, 50U, out, sizeof(out), &olen);
        HexFrame_FeedByte(&hp, 0x55U, 201U, 50U, out, sizeof(out), &olen);
        got = 0U;
        for (i = 0U; i < flen; i++) {
            if (HexFrame_FeedByte(&hp, frame[i], 260U + (uint32_t)i, 50U, out, sizeof(out), &olen)) got = 1U;
        }
        if (!got || olen != 3U) return 1;

        HexFrame_Init(&hp, 0xA5U, 0U, 3U, HEX_CHECK_XOR8, 0U, 0U);
        flen = HexFrame_Build(&hp, src, 3U, frame, sizeof(frame));
        if (flen != 5U) return 1;
        got = 0U;
        for (i = 0U; i < flen; i++) {
            if (HexFrame_FeedByte(&hp, frame[i], 300U + (uint32_t)i, 50U, out, sizeof(out), &olen)) got = 1U;
        }
        if (!got || olen != 3U || memcmp(out, src, 3U) != 0) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "space_ints_and_angle_tags")) {
        int32_t v3[3] = {0, 0, 0};
        int32_t var[12];
        uint8_t cnt = 0U;
        char body[40];
        int32_t freq = 0, duty = 0;
        uint8_t chk = 0U;
        if (!CmdParser_ParseSpaceInts("LIMIT 900 1200 1300", "LIMIT", v3, 3U)) return 1;
        if (v3[0] != 900 || v3[1] != 1200 || v3[2] != 1300) return 1;
        if (CmdParser_ParseSpaceInts("limit 900 1200 1300", "LIMIT", v3, 3U)) return 1;
        if (!CmdParser_ParseSpaceIntsNoCase("limit 900 1200 1300", "LIMIT", v3, 3U)) return 1;
        if (!CmdParser_ExtractAngleBody("SET=<FREQ:1500,DUTY:40>", "SET=", body, sizeof(body))) return 1;
        if (!CmdParser_ParseTagInt(body, "FREQ:", 100, 5000, &freq) || freq != 1500) return 1;
        if (!CmdParser_ParseTagInt(body, "DUTY:", 10, 90, &duty) || duty != 40) return 1;
        if (!CmdParser_ParseVarCsv("01,02,03,04", ',', var, 4U, 12U, &cnt) || cnt != 4U || var[3] != 4) return 1;
        if (CmdParser_CalcAsciiSum8("AB", 2U) != (uint8_t)('A' + 'B')) return 1;
        if (!CmdParser_ParseHexByte("3f", &chk) || chk != 0x3FU) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, [
        "crlf", "idle_ok", "idle_err_recover",
        "int_and_keyint", "fixed_point", "csv_and_colon", "trim_and_nocase", "hex_frame",
        "space_ints_and_angle_tags",
    ])


def run_pwmout_tests() -> dict:
    header = (KIT_DIR / "PwmOut.h").read_text(encoding="utf-8")
    source = (KIT_DIR / "PwmOut.c").read_text(encoding="utf-8").replace('#include "PwmOut.h"', "")
    program = "#define HOST_TEST 1\n" + header + "\n" + source + """
#include <math.h>
int main(int argc, char **argv)
{
    uint16_t psc, arr, ccr;
    uint32_t hz;
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "1hz_50")) {
        if (!PwmOut_Calc(72000000U, 1U, 500U, &psc, &arr, &ccr)) return 1;
        double actual = 72000000.0 / (((double)psc + 1.0) * ((double)arr + 1.0));
        if (fabs(actual - 1.0) / 1.0 >= 0.0001) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "2khz_99")) {
        if (!PwmOut_Calc(72000000U, 2000U, 990U, &psc, &arr, &ccr)) return 1;
        double period = (double)arr + 1.0;
        double duty = (double)ccr / period;
        if (fabs(duty - 0.99) >= 0.001) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "5khz_5_50")) {
        if (!PwmOut_Calc(72000000U, 5000U, 50U, &psc, &arr, &ccr)) return 1;
        if (fabs((double)ccr / ((double)arr + 1.0) - 0.05) >= 0.001) return 1;
        if (!PwmOut_Calc(72000000U, 5000U, 500U, &psc, &arr, &ccr)) return 1;
        if (fabs((double)ccr / ((double)arr + 1.0) - 0.50) >= 0.001) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "sweep_50_2000")) {
        for (hz = 50U; hz <= 2000U; hz += 50U) {
            if (!PwmOut_Calc(72000000U, hz, 500U, &psc, &arr, &ccr)) return 1;
            double actual = 72000000.0 / (((double)psc + 1.0) * ((double)arr + 1.0));
            if (fabs(actual - (double)hz) / (double)hz >= 0.001) return 1;
        }
        return 0;
    }
    if (!strcmp(argv[1], "invalid")) {
        if (PwmOut_Calc(72000000U, 0U, 500U, &psc, &arr, &ccr)) return 1;
        if (PwmOut_Calc(72000000U, 1000U, 1001U, &psc, &arr, &ccr)) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["1hz_50", "2khz_99", "5khz_5_50", "sweep_50_2000", "invalid"])


def run_taskframe_tests() -> dict:
    header = (KIT_DIR / "TaskFrame.h").read_text(encoding="utf-8")
    source = (KIT_DIR / "TaskFrame.c").read_text(encoding="utf-8").replace('#include "TaskFrame.h"', "")
    program = "#define HOST_TEST 1\n" + header + "\n" + source + """
static char log_buf[64];
static void append_log(const char *s) {
    size_t cur = strlen(log_buf);
    size_t add = strlen(s);
    if (cur + add + 1U < sizeof(log_buf)) {
        memcpy(log_buf + cur, s, add + 1U);
    }
}
static void t0_enter(uint32_t now) { (void)now; append_log("E0 "); }
static void t0_exit(uint32_t now)  { (void)now; append_log("X0 "); }
static void t1_enter(uint32_t now) { (void)now; append_log("E1 "); }
static void t1_exit(uint32_t now)  { (void)now; append_log("X1 "); }

int main(int argc, char **argv)
{
    static const TaskDef tasks[2] = {
        {"Task01", t0_enter, 0, t0_exit},
        {"SBQ",    t1_enter, 0, t1_exit},
    };
    if (argc != 2) return 2;
    log_buf[0] = '\\0';
    TaskFrame_Init(tasks, 2U, 0U, 0U);

    if (!strcmp(argv[1], "switch_and_same")) {
        if (!TaskFrame_Switch(1U, 10U)) return 1;
        if (!TaskFrame_Switch(1U, 20U)) return 1;
        if (TaskFrame_Current() != 1U) return 1;
        if (strcmp(log_buf, "E0 X0 E1 X1 E1 ") != 0) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "cmd_trim_and_unknown")) {
        if (!TaskFrame_HandleCommand("SBQ  \\r\\n", 10U)) return 1;
        if (TaskFrame_Current() != 1U) return 1;
        if (TaskFrame_HandleCommand("sbq", 20U)) return 1;
        if (TaskFrame_HandleCommand("UNKNOWN", 30U)) return 1;
        if (TaskFrame_Switch(2U, 40U)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "substep_flow")) {
        if (TaskFrame_Step() != 0U) return 1;
        if (TaskFrame_StepJustEntered() != 1U) return 1;
        if (TaskFrame_StepJustEntered() != 0U) return 1;
        if (TaskFrame_StepElapsed(99U, 100U) != 0U) return 1;
        if (TaskFrame_StepElapsed(100U, 100U) != 1U) return 1;
        TaskFrame_NextStep(2U, 100U);
        if (TaskFrame_Step() != 2U || TaskFrame_StepJustEntered() != 1U) return 1;
        TaskFrame_Switch(1U, 150U);
        if (TaskFrame_Step() != 0U || TaskFrame_StepJustEntered() != 1U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "cleanup_hook_and_next_prev")) {
        if (TaskFrame_SwitchIfChanged(0U, 10U) != 0U) return 1;
        if (TaskFrame_SwitchNext(20U) != 1U || TaskFrame_Current() != 1U) return 1;
        if (TaskFrame_SwitchPrev(30U) != 1U || TaskFrame_Current() != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "cmd_nocase")) {
        if (!TaskFrame_HandleCommandNoCase("sbq \\r\\n", 10U)) return 1;
        if (TaskFrame_Current() != 1U) return 1;
        if (!TaskFrame_HandleCommandNoCase("tAsK01", 20U)) return 1;
        if (TaskFrame_Current() != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "wraparound")) {
        TaskFrame_NextStep(1U, 0xFFFFFFF0U);
        if (TaskFrame_StepElapsed(0xFFFFFFF5U, 10U) != 0U) return 1;
        if (TaskFrame_StepElapsed(0x00000010U, 32U) != 1U) return 1;
        TaskFrame_Switch(1U, 0xFFFFFFF0U);
        if (TaskFrame_TaskElapsedMs(0x00000010U) != 32U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "period_gate")) {
        PeriodGate g = {0U, 0U};
        if (PeriodGate_Ready(&g, 100U, 50U) != 0U) return 1;
        if (PeriodGate_Ready(&g, 149U, 50U) != 0U) return 1;
        if (PeriodGate_Ready(&g, 150U, 50U) != 1U) return 1;
        if (PeriodGate_Ready(&g, 199U, 50U) != 0U) return 1;
        if (PeriodGate_Ready(&g, 500U, 50U) != 1U) return 1;
        if (PeriodGate_Ready(&g, 510U, 50U) != 0U) return 1;
        PeriodGate_Reset(&g, 0xFFFFFFF0U);
        if (PeriodGate_Ready(&g, 0x00000010U, 32U) != 1U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "step_remain")) {
        TaskFrame_NextStep(1U, 1000U);
        if (TaskFrame_StepElapsedMs(1400U) != 400U) return 1;
        if (TaskFrame_StepRemainMs(1400U, 1500U) != 1100U) return 1;
        if (TaskFrame_StepRemainMs(3000U, 1500U) != 0U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["switch_and_same", "cmd_trim_and_unknown", "substep_flow", "cleanup_hook_and_next_prev", "cmd_nocase", "wraparound", "period_gate", "step_remain"])


def run_audit_tests() -> dict:
    audit_py = ROOT / "tools" / "stm32_hw_audit.py"
    cases = {
        "motor_capture_conflict": ("Motor_Init(72000000, GPIOA, 1, GPIOA, 2);\nCapture_Init(72000000);\n", 1),
        "adc_capture_conflict": ("AdcSimple_Init(GPIOA, GPIO_Pin_4);\nCapture_Init(72000000);\n", 1),
        "pa8_conflict": ("PhaseSync_Init();\nUltrasonic_Init(GPIOB, GPIO_Pin_13, GPIOA, GPIO_Pin_8);\n", 1),
        "pb14_ok": ("PhaseSync_Init();\nUltrasonic_Init(GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14);\n", 0),
        "oled_mixed": ("OLED_ShowString(1, 1, \"A\");\nOLED_GFX_Clear();\n", 1),
        "raw_serial_printf": ("Serial_Printf(\"HI\");\n", 1),
        "freqcap_phasesync_conflict": ("FreqCap_Init(72000000U);\nPhaseSync_Init();\n", 1),
        "task_service_delay": ("}\nstatic void Task1_Service(uint32_t now) {\n    Delay_ms(500);\n", 1),
        "mm_div_1000": ("uint32_t cm = dist_mm / 1000U;\n", 1),
        "keymatrix_dup_pin": ("KeyMatrix_SetRowPin(0, GPIOA, GPIO_Pin_7);\nKey_InitChannel(0, GPIOA, GPIO_Pin_7);\n", 1),
        "uart2_pin_conflict": ("Uart2_Init(9600U);\nKey_InitChannel(0U, GPIOA, GPIO_Pin_2);\n", 1),
        "adc_readpin_capture_conflict": ("AdcSimple_ReadPinMv(GPIOA, GPIO_Pin_4, 8U, 3300U, &mv);\nCapture_Init(72000000U);\n", 1),
        "adc_rawtomv_capture_ok": ("Capture_Init(72000000U);\nmv = AdcSimple_RawToMv(2048U, 3300U);\n", 0),
        "adc_pin_as_channel": ("AdcSimple_ReadRaw(GPIO_Pin_4, &r);\n", 1),
        "adc_invalid_pin": ("AdcSimple_ReadPinMv(GPIOB, GPIO_Pin_12, 8U, 3300U, &mv);\n", 1),
        "oled_blocked_pb5": ("RgbLed_Init(GPIOB, GPIO_Pin_0, GPIOB, GPIO_Pin_1, GPIOB, GPIO_Pin_5, 1U);\n", 1),
        "oled_blocked_pb6": ("Key_InitChannel(0U, GPIOB, GPIO_Pin_6);\n", 1),
        "oled_blocked_tim4": ("PwmOut_Init(&p, TIM4, 1U, 72000000U);\n", 1),
        "buzzer_capture_tim3_conflict": ("Buzzer_Init(72000000U);\nCapture_Init(72000000U);\n", 1),
        "buzzer_pa1_capture_ok": ("Buzzer_InitPin(GPIOA, GPIO_Pin_1, 72000000U);\nCapture_Init(72000000U);\n", 0),
        "buzzer_pa6_dup_pin": ("Buzzer_Init(72000000U);\nAdcSimple_Init(GPIOA, GPIO_Pin_6);\n", 1),
        "oled_double_format_fail": ("OledUi_DrawRow(1U, row);\n", 1),
        "oled_format_literal_ok": ("OledUi_DrawRow(1U, \"D:%u%%\", duty);\n", 0),
        "oled_enum_overflow_fail": ("const char *w = \"TRIANGLE\";\nOledUi_DrawRowInvert(0U, \"-%02u- %s %uHz\", sec, w, hz);\n", 1),
        "oled_split_row_ok": ("OledUi_DrawSplitRow(0U, 1U, left, right);\n", 0),
        "oled_row_oob_fail": ("OledUi_DrawRow(4U, \"HI\");\n", 1),
        "oled_small_row_oob_fail": ("OledUi_DrawSmallRow(8U, \"HI\");\n", 1),
        "oled_strfmt_double_format_fail": ("OledUi_DrawStrFmt(0U, 0U, 0U, msg);\n", 1),
        "oled_zh_oob_fail": ("OledUi_DrawGlyphs16x16(112U, 16U, g, 2U);\n", 1),
        "oled_zh_ok": ("OledUi_DrawGlyphs16x16Ex(96U, 0U, g, 2U, 1U);\n", 0),
        "oled_splitbar_oob_fail": ("OledUi_DrawSplitBar(0U, 56U, 123U, 1U, \"L\", \"R\");\n", 1),
        "bool_ret_adc_inverted_fail": ("if (AdcSimple_ReadPinRaw(GPIOA, GPIO_Pin_4, 8U, &raw) != 0U) { Serial_SendString(\"ERR\\r\\n\"); return; }\n", 1),
        "bool_ret_adc_ok": ("if (AdcSimple_ReadPinRaw(GPIOA, GPIO_Pin_4, 8U, &raw) == 0U) return;\n", 0),
        "bool_ret_adc_success_branch_ok": ("if (AdcSimple_ReadPinRaw(GPIOA, GPIO_Pin_4, 8U, &raw) != 0U) { x = raw; }\n", 0),
        "bool_ret_csv_or_inverted_fail": ("if (CmdParser_ParseKeyCsv(line, \"SET_PWM=\", ',', v, 2U) != 0U || v[0] < 100) { Serial_SendString(\"ERR\\r\\n\"); return; }\n", 1),
        "bool_ret_csv_err_branch_fail": ("if (CmdParser_ParseKeyCsv(line, \"SET_PWM=\", ',', v, 2U) != 0U) { Serial_SendString(\"ERR\\r\\n\"); }\n", 1),
        "bool_ret_csv_and_ok": ("if (CmdParser_ParseKeyCsv(line, \"SET_PWM=\", ',', v, 2U) != 0U && v[0] >= 100) { ok = 1; }\n", 0),
        "parsekey_no_eq_fail": ("if (CmdParser_ParseKeyCsv(line, \"SET_PWM\", ',', v, 2U) == 0U) return;\n", 1),
        "parsekey_with_colon_ok": ("if (CmdParser_ParseKeyCsv(line, \"TIME:\", ':', v, 3U) == 0U) return;\n", 0),
        "keymatrix_struct_dup_pin_fail": ("static const KeyMatrixPin rows[4] = {{GPIOB, GPIO_Pin_12},{GPIOB, GPIO_Pin_13},{GPIOB, GPIO_Pin_14},{GPIOB, GPIO_Pin_15}};\nDht11_Init(GPIOB, GPIO_Pin_15);\n", 1),
        "keymatrix_struct_ok": ("static const KeyMatrixPin rows[4] = {{GPIOB, GPIO_Pin_12},{GPIOB, GPIO_Pin_13},{GPIOB, GPIO_Pin_14},{GPIOB, GPIO_Pin_15}};\nDht11_Init(GPIOB, GPIO_Pin_11);\n", 0),
        "shared_period_gate_fail": ("if (PeriodGate_Ready(&g_draw_gate, now, 200U)) {}\nif (PeriodGate_Ready(&g_draw_gate, now, 1500U)) {}\n", 1),
        "same_period_gate_ok": ("if (PeriodGate_Ready(&g_draw_gate, now, 200U)) {}\nif (PeriodGate_Ready(&g_t2_gate, now, 1500U)) {}\n", 0),
        "us_echo_not_ft_fail": ("Ultrasonic_Init(GPIOA, GPIO_Pin_4, GPIOA, GPIO_Pin_5);\n", 1),
        "us_echo_ft_ok": ("Ultrasonic_Init(GPIOA, GPIO_Pin_5, GPIOB, GPIO_Pin_11);\nUltrasonic_EnableExti();\nUltrasonic_PollAsyncMm(now, &mm);\n", 0),
        "us_no_exti_fail": ("Ultrasonic_Init(GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14);\nUltrasonic_PollAsyncMedianMm(now, &mm);\n", 1),
        "exti_line_conflict_fail": ("Ultrasonic_Init(GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_1);\nUltrasonic_EnableExti();\nEncoder_Init(GPIOA, GPIO_Pin_1, GPIOB, GPIO_Pin_11);\nEncoder_EnableExti();\n", 1),
        "key_ch_dup_fail": ("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nKey_InitChannel(0U, GPIOB, GPIO_Pin_11);\n", 1),
        "key_ch_oob_fail": ("Key_InitChannel(6U, GPIOA, GPIO_Pin_7);\n", 1),
        "key_osc_pin_fail": ("Key_InitChannel(0U, GPIOC, GPIO_Pin_14);\n", 1),
        "key_multi_poll_fail": ("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nKey_PollPressed(0U, 0U);\nKey_PollEvent(0U, 0U, 800U);\n", 1),
        "div_zero_literal_fail": ("int x = 100 / 0;\n", 1),
        "us_dual_exti_conflict_fail": ("Ultrasonic_InitCh(0U, GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14);\nUltrasonic_InitCh(1U, GPIOB, GPIO_Pin_12, GPIOA, GPIO_Pin_14);\nUltrasonic_EnableExti();\n", 1),
        "us_dual_not_ft_fail": ("Ultrasonic_InitCh(0U, GPIOB, GPIO_Pin_13, GPIOB, GPIO_Pin_14);\nUltrasonic_InitCh(1U, GPIOB, GPIO_Pin_12, GPIOA, GPIO_Pin_5);\n", 1),
        "mv_div_100_fail": ("OledUi_DrawSmallStrFmt(0U, 48U, 0U, \"Vpp:%u.%02uV\", (unsigned)(span_mv / 100U), (unsigned)(span_mv % 100U));\n", 1),
        "mv_div_1000_ok": ("OledUi_DrawSmallStrFmt(0U, 48U, 0U, \"Vpp:%u.%02uV\", (unsigned)(span_mv / 1000U), (unsigned)((span_mv / 10U) % 100U));\n", 0),
        "glyph_array_oob_fail": ("#include \"ScopeFont.h\"\nOledUi_DrawGlyphs16x16(48U, 0U, &ScopeGlyphs[11], 3U);\n", 1),
        "glyph_array_macro_oob_fail": ("#include \"ScopeFont.h\"\n#define BAD_CNT 3U\nOledUi_DrawGlyphs16x16(48U, 0U, &ScopeGlyphs[11], BAD_CNT);\n", 1),
        "glyph_array_ok": ("#include \"ScopeFontOk.h\"\nOledUi_DrawGlyphs16x16(48U, 0U, &ScopeGlyphs[11], 3U);\n", 0),
        "bool_ret_true_return_1_ok": ("if (CmdParser_ParseUInt(s, 0U, 9U, &v) != 0U) return 1U;\n", 0),
        "pa8_initch_conflict_fail": ("PhaseSync_Init();\nUltrasonic_InitCh(0U, GPIOB, GPIO_Pin_13, GPIOA, GPIO_Pin_8);\n", 1),
        "cross_fn_key_poll_fail": ("void Task1(void) { Key_PollPressed(0U, 0U); }\n", 1),
        "dead_code_and_text_not_calls": ('const char *note = "AdcSimple_Init(GPIOA, GPIO_Pin_13)";\n#if 0\nCapture_Init(72000000U); Motor_Init(72000000U);\n#endif\n', 0),
        "valid_mm_to_meter": ("uint32_t range_m = range_mm / 1000U;\n", 0),
        "read_success_return_ok": ("if (AdcSimple_ReadPinRaw(GPIOA, GPIO_Pin_4, 8U, &raw) != 0U) return 0U;\n", 0),
        "parsekey_delimiter_free_ok": ('if (CmdParser_ParseKeyInt(line, "DUTY", 1, 99, &v) == 0U) return;\n', 0),
        "alternate_key_polls_ok": ("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nif (mode) { Key_PollPressed(0U, now); } else { Key_PollEvent(0U, now, 800U); }\n", 0),
        "alternate_gates_ok": ("if (mode) { PeriodGate_Ready(&gate, now, 50U); } else { PeriodGate_Ready(&gate, now, 99U); }\n", 0),
        "same_mode_key_poll_fails": ("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nKey_PollPressed(0U, now); Key_PollPressed(0U, now);\n", 1),
        "literal_buffer_would_truncate": ('char msg[5]; sprintf(msg, "%06u", 7U);\n', 1),
        "small_buffer_fits": ('char row[8]; sprintf(row, "%02u", 7U);\n', 0),
        "macro_reserved_pin_fails": ("#define BUTTON_PORT GPIOA\n#define BUTTON_PIN GPIO_Pin_13\nKey_InitChannel(0U, BUTTON_PORT, BUTTON_PIN);\n", 1),
        "key_two_actions_warn": ("Key_InitChannel(0U, GPIOA, GPIO_Pin_7);\nif (Key_PollPressed(0U, now)) { SoftTimer_Start(&t, now); TaskFrame_SwitchNext(now); }\n", 0),
        "unverified_flash_page_fails": ("FlashStore_Save(1U, &config, sizeof(config));\n", 1),
        "cm_mm_bad_define": ("#define RANGE_MM 2500U /* 25cm */\n", 1),
        "cm_mm_bad_compare": ("if (range_mm < 1500U) { flag = 1; } // 15cm\n", 1),
        "cm_mm_bad_compare_alias": ("#define DIST_MM 1500U\nif (range < DIST_MM) { flag = 1; } // 15cm\n", 1),
        "cm_mm_expression_not_literal": ("if (range_mm < 2500U / 10U) { flag = 1; } // 25cm\n", 0),
        "cm_mm_good_and_inactive": ("#if 0\n#define OLD_MM 2500U // 25cm\n#endif\n#define RANGE_MM 250U /* 25cm */\nconst char *text = \"// 25cm\";\n", 0),
        "cm_mm_bad_range_define": ("#define T3_BLUE_MM 1500U /* 15~25cm(含端点)蓝；<15cm 红 */\n", 1),
        "cm_mm_bad_range_only_define": ("#define T3_BLUE_MM 1500U /* 15-25cm */\n", 1),
        "cm_mm_range_valid_overlap_ok": ("#define MAX_MM 1000U /* 10~100cm */\n", 0),
        "cm_mm_range_explicit_mm_ok": ("#define LIMIT_MM 200U /* 2~400cm, 200mm */\n", 0),
        "capture_restart_rate_only": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } }\n", 1),
        "capture_restart_shared_tail": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); } Capture_Start(); }\n", 0),
        "capture_one_shot_ok": ("if (Capture_Poll(&stats) == 1U) { ready = 1U; }\n", 0),
        "capture_restart_helper_rate_only": (
            "static void T4_SetRateGear(uint32_t new_rate) {\n"
            "  if (new_rate == g_rate) return;\n"
            "  Capture_Stop();\n"
            "  if (Capture_SetRate(new_rate) != 0U) { g_rate = new_rate; }\n"
            "  Capture_Start();\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t poll = Capture_Poll(&g_stats);\n"
            "  if (poll != 1U) return;\n"
            "  if (spp < 20U) { T4_SetRateGear(want); }\n"
            "}\n",
            1,
        ),
        "capture_restart_helper_uncond_ok": (
            "static void T4_ApplyGearAndStart(uint32_t new_rate) {\n"
            "  if (new_rate != g_rate) { Capture_Stop(); Capture_SetRate(new_rate); g_rate = new_rate; }\n"
            "  Capture_Start();\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t poll = Capture_Poll(&g_stats);\n"
            "  if (poll != 1U) return;\n"
            "  T4_ApplyGearAndStart(want);\n"
            "}\n",
            0,
        ),
        "cm_mm_bad_min_overlap": ("#define MIN_MM 1000U /* 10~100cm */\n", 1),
        "cm_mm_ambiguous_overlap_warn": ("#define THRESH_MM 1000U /* 10~100cm */\n", 0),
        "cm_mm_bad_both_units_range": ("#define T3_BLUE_MM 1500U /* 15cm-25cm */\n", 1),
        "cm_mm_two_compares_nearest_only_ok": ("if (far_mm > 2500U && near_mm < 250U) { flag = 1; } // 25cm\n", 0),
        "capture_restart_else_nested_if_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } else { if (retry) Capture_Start(); } }\n", 1),
        "capture_restart_early_return_before_tail_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } if (err) return; Capture_Start(); }\n", 1),
        "cm_mm_bad_chinese_suffix": ("#define T3_GREEN_MM 2500U /* 25cm报警阈值 */\n", 1),
        "cm_mm_bad_min_other_end_mm": ("#define MIN_MM 1000U /* 10~100cm, 上限1000mm */\n", 1),
        "capture_restart_ternary_not_fallback_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } retry ? Capture_Start() : (void)0; }\n", 1),
        "capture_restart_shortcircuit_not_fallback_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } retry && (Capture_Start(), 1); }\n", 1),
        "rgb_polarity_common_cathode_fail": ("RgbLed_Init(GPIOB, GPIO_Pin_0, GPIOB, GPIO_Pin_1, GPIOB, GPIO_Pin_10, 0U);\n", 1),
        "rgb_polarity_common_anode_ok": ("RgbLed_Init(GPIOB, GPIO_Pin_0, GPIOB, GPIO_Pin_1, GPIOB, GPIO_Pin_10, 1U);\n", 0),
        "rgb_polarity_explicit_cathode_arch_ok": ("RgbLed_Init(GPIOB, GPIO_Pin_0, GPIOB, GPIO_Pin_1, GPIOB, GPIO_Pin_10, 0U);\n", 0),
        "capture_restart_deleted_only_start_warn": (
            "static void T4_SetRateOnly(uint32_t new_rate) {\n"
            "  if (new_rate == g_rate) return;\n"
            "  Capture_Stop();\n"
            "  if (Capture_SetRate(new_rate) != 0U) { g_rate = new_rate; }\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t poll = Capture_Poll(&g_stats);\n"
            "  if (poll != 1U) return;\n"
            "  if (spp < 20U) { T4_SetRateOnly(want); }\n"
            "}\n",
            0,
        ),
        "capture_restart_braced_if_single_else_ok": (
            "static void Gear(uint32_t r) { Capture_SetRate(r); Capture_Start(); }\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { if (want != rate) { Gear(want); } else Capture_Start(); }\n"
            "}\n",
            0,
        ),
        "capture_restart_single_if_braced_else_warn": (
            "static void Gear(uint32_t r) { Capture_SetRate(r); Capture_Start(); }\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { if (stable) Show(); else { Gear(want); } }\n"
            "}\n",
            1,
        ),
        "cm_mm_near_sensor_var_ok": ("if (near_mm < 1000U) { flag = 1; } // 10~100cm 有效量程，此处比较上限100cm\n", 0),
        "capture_restart_while_loop_not_fallback_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } while (retry) { Capture_Start(); } }\n", 1),
        "capture_restart_for_loop_not_fallback_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); } for (i = 0; i < n; i++) Capture_Start(); }\n", 1),
        "capture_restart_macro_in_body_not_fallback_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (want != rate) { Capture_SetRate(want); Capture_Start(); }\n#define UNUSED() Capture_Start()\n}\n", 1),
        "capture_restart_else_only_branch_warn": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (keep) { ok = 1; } else { Capture_SetRate(want); Capture_Start(); } }\n", 1),
        "capture_restart_single_stmt_if_else_ok": (
            "static void Gear(uint32_t r) { Capture_SetRate(r); Capture_Start(); }\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { if (want != rate) Gear(want); else Capture_Start(); }\n"
            "}\n",
            0,
        ),
        "capture_restart_start_then_return_ok": (
            "static void T4_ApplyOnce(uint32_t new_rate) {\n"
            "  if (new_rate != g_rate) { Capture_SetRate(new_rate); Capture_Start(); return; }\n"
            "  Capture_Start();\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { T4_ApplyOnce(want); }\n"
            "}\n",
            0,
        ),
        "capture_restart_timeout_else_if_ok": ("st = Capture_Poll(&stats);\nif (st == 1U) { if (cap_rate != want) { Capture_SetRate(want); } Capture_Start(); } else if ((now - t0) >= Capture_GetTimeoutMs()) { if (cap_rate != 2000U) { Capture_SetRate(2000U); } Capture_Start(); }\n", 0),
        "capture_restart_single_stmt_helper_warn": (
            "static void Gear(uint32_t r) { Capture_SetRate(r); Capture_Start(); }\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { if (want != rate) Gear(want); }\n"
            "}\n",
            1,
        ),
        "capture_restart_macro_eq_and_struct_ret": (
            "#define IS_EQ(a, b) ((a) == (b))\n"
            "struct Val *Gear(uint32_t r) { if (r == g_rate) return 0; Capture_SetRate(r); Capture_Start(); return 0; }\n"
            "static void (*Choose(int k))(void) { return 0; }\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t st = Capture_Poll(&stats);\n"
            "  if (st == 1U) { if (want != rate) { Gear(want); } }\n"
            "}\n",
            1,
        ),
        "capture_restart_helper_else_cannot_save_early_return": (
            "static void T4_SetRateGear(uint32_t new_rate) {\n"
            "  if (new_rate == g_rate) return;\n"
            "  Capture_Stop();\n"
            "  if (Capture_SetRate(new_rate) != 0U) { g_rate = new_rate; }\n"
            "  Capture_Start();\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t poll = Capture_Poll(&g_stats);\n"
            "  if (poll != 1U) return;\n"
            "  if (spp < 20U) { T4_SetRateGear(want); }\n"
            "  else { Capture_Start(); }\n"
            "}\n",
            1,
        ),
        "capture_restart_helper_shared_tail_ok": (
            "static void T4_SetRateOnly(uint32_t new_rate) {\n"
            "  if (new_rate == g_rate) return;\n"
            "  Capture_Stop();\n"
            "  if (Capture_SetRate(new_rate) != 0U) { g_rate = new_rate; }\n"
            "}\n"
            "static void TaskScope_Service(void) {\n"
            "  uint8_t poll = Capture_Poll(&g_stats);\n"
            "  if (poll != 1U) return;\n"
            "  if (spp < 20U) { T4_SetRateOnly(want); }\n"
            "  Capture_Start();\n"
            "}\n",
            0,
        ),
        "gbk_comments_keep_units": ("#define RANGE_MM 2500U /* 阈值 25cm */\n", 1),
        "phasesync_always_on_warn": ("PhaseSync_Init();\nSerial_GetRxByte(&b);\nPhaseSync_Service(1U);\n", 0),
    }
    out = {}
    with tempfile.TemporaryDirectory() as td:
        for name, (body, expected_exit) in cases.items():
            pdir = Path(td) / name / "User"
            pdir.mkdir(parents=True, exist_ok=True)
            if name in ("glyph_array_oob_fail", "glyph_array_macro_oob_fail"):
                (pdir / "ScopeFont.h").write_text("static const uint16_t ScopeGlyphs[13][16] = {{0}};\n", encoding="utf-8")
            elif name == "glyph_array_ok":
                (pdir / "ScopeFontOk.h").write_text("static const uint16_t ScopeGlyphs[16][16] = {{0}};\n", encoding="utf-8")
            if name == "parsekey_no_eq_fail":
                (pdir.parent / "TASK_SPEC.md").write_text("设置命令 `SET_PWM=频率,占空比`。\n", encoding="utf-8")
            if name == "rgb_polarity_explicit_cathode_arch_ok":
                (pdir.parent / "ARCH.md").write_text("RGB 固定共阴模块\n", encoding="utf-8")
            if name in (
                "cross_fn_key_poll_fail",
                "capture_restart_helper_rate_only",
                "capture_restart_helper_uncond_ok",
                "capture_restart_helper_else_cannot_save_early_return",
                "capture_restart_helper_shared_tail_ok",
                "capture_restart_single_stmt_helper_warn",
                "capture_restart_macro_eq_and_struct_ret",
                "capture_restart_single_stmt_if_else_ok",
                "capture_restart_start_then_return_ok",
                "capture_restart_deleted_only_start_warn",
                "capture_restart_braced_if_single_else_ok",
                "capture_restart_single_if_braced_else_warn",
            ):
                (pdir / "main.c").write_text(body + "int main(void) {\nKey_InitChannel(0U, GPIOA, GPIO_Pin_7);\nTask1();\nKey_PollEvent(0U, 0U, 800U);\nreturn 0;\n}\n", encoding="utf-8")
            else:
                encoding = "gbk" if name == "gbk_comments_keep_units" else "utf-8"
                (pdir / "main.c").write_text("int main(void) {\n" + body + "return 0;\n}\n", encoding=encoding)
            res = subprocess.run([sys.executable, "-X", "utf8", str(audit_py), str(Path(td) / name)],
                                 capture_output=True, text=True, encoding="utf-8")
            ok = res.returncode == expected_exit
            if name.startswith("cm_mm_bad") or name == "gbk_comments_keep_units":
                ok = ok and "FAIL HW_CM_MM_10X" in res.stdout
            if name == "cm_mm_ambiguous_overlap_warn":
                ok = ok and "WARN HW_CM_MM_AMBIGUOUS" in res.stdout
            if name == "rgb_polarity_common_cathode_fail":
                ok = ok and ("FAIL HW_RGB_POLARITY_MISMATCH" in res.stdout)
            if name == "cm_mm_near_sensor_var_ok":
                ok = ok and ("HW_CM_MM_" not in res.stdout)
            if name in {
                "capture_restart_rate_only",
                "capture_restart_shared_tail",
                "capture_one_shot_ok",
                "capture_restart_helper_rate_only",
                "capture_restart_helper_uncond_ok",
                "capture_restart_helper_else_cannot_save_early_return",
                "capture_restart_helper_shared_tail_ok",
                "capture_restart_else_nested_if_warn",
                "capture_restart_early_return_before_tail_warn",
                "capture_restart_timeout_else_if_ok",
                "capture_restart_single_stmt_helper_warn",
                "capture_restart_macro_eq_and_struct_ret",
                "capture_restart_while_loop_not_fallback_warn",
                "capture_restart_for_loop_not_fallback_warn",
                "capture_restart_macro_in_body_not_fallback_warn",
                "capture_restart_else_only_branch_warn",
                "capture_restart_single_stmt_if_else_ok",
                "capture_restart_start_then_return_ok",
                "capture_restart_ternary_not_fallback_warn",
                "capture_restart_shortcircuit_not_fallback_warn",
                "capture_restart_deleted_only_start_warn",
                "capture_restart_braced_if_single_else_ok",
                "capture_restart_single_if_braced_else_warn",
            }:
                ok = ok and ("HW_CAPTURE_RESTART_BRANCH" in res.stdout) == (
                    name in {
                        "capture_restart_rate_only",
                        "capture_restart_helper_rate_only",
                        "capture_restart_helper_else_cannot_save_early_return",
                        "capture_restart_else_nested_if_warn",
                        "capture_restart_early_return_before_tail_warn",
                        "capture_restart_single_stmt_helper_warn",
                        "capture_restart_macro_eq_and_struct_ret",
                        "capture_restart_while_loop_not_fallback_warn",
                        "capture_restart_for_loop_not_fallback_warn",
                        "capture_restart_macro_in_body_not_fallback_warn",
                        "capture_restart_else_only_branch_warn",
                        "capture_restart_ternary_not_fallback_warn",
                        "capture_restart_shortcircuit_not_fallback_warn",
                        "capture_restart_deleted_only_start_warn",
                        "capture_restart_single_if_braced_else_warn",
                    }
                )
            if name == "capture_restart_deleted_only_start_warn":
                ok = ok and "WARN HW_CAPTURE_RESTART_BRANCH" in res.stdout
            if name == "phasesync_always_on_warn":
                ok = ok and ("WARN HW_PHASESYNC_ALWAYS_ON" in res.stdout)
            if name == "unverified_flash_page_fails":
                ok = ok and ("FAIL HW_FLASHSTORE_PAGE" in res.stdout)
            if name == "key_two_actions_warn":
                ok = ok and ("WARN HW_KEY_DUAL_ACTION" in res.stdout)
            out[name] = {"ok": ok, "detail": res.stdout.strip()}
    return out


def run_extra_kit_tests() -> dict:
    stub = """#include <stdint.h>
typedef int GPIO_TypeDef;
static int host_gpio_a, host_gpio_b, host_gpio_c;
#define GPIOA (&host_gpio_a)
#define GPIOB (&host_gpio_b)
#define GPIOC (&host_gpio_c)
#define GPIO_Pin_0 0x0001U
#define GPIO_Pin_1 0x0002U
#define GPIO_Pin_4 0x0010U
#define Bit_SET 1
#define ENABLE 1
#define RCC_APB2Periph_GPIOA 1
#define RCC_APB2Periph_GPIOB 2
#define RCC_APB2Periph_GPIOC 4
#define GPIO_Mode_IPU 0
#define GPIO_Speed_2MHz 0
typedef struct { uint16_t GPIO_Pin; uint8_t GPIO_Mode; uint8_t GPIO_Speed; } GPIO_InitTypeDef;
static void RCC_APB2PeriphClockCmd(uint32_t c, int e) { (void)c; (void)e; }
static void GPIO_Init(GPIO_TypeDef *p, GPIO_InitTypeDef *g) { (void)p; (void)g; }
static int GPIO_ReadInputDataBit(GPIO_TypeDef *p, uint16_t pin) { (void)p; (void)pin; return 0; }
"""
    us_h = (KIT_DIR / "Ultrasonic.h").read_text(encoding="utf-8").replace('#include "stm32f10x.h"', stub)
    us_c = (KIT_DIR / "Ultrasonic.c").read_text(encoding="utf-8").replace('#include "Ultrasonic.h"', "")
    enc_h = (KIT_DIR / "Encoder.h").read_text(encoding="utf-8").replace('#include "stm32f10x.h"', "")
    enc_c = (KIT_DIR / "Encoder.c").read_text(encoding="utf-8").replace('#include "Encoder.h"', "")
    adc_h = (KIT_DIR / "AdcSimple.h").read_text(encoding="utf-8").replace('#include "stm32f10x.h"', "")
    adc_c = (KIT_DIR / "AdcSimple.c").read_text(encoding="utf-8").replace('#include "AdcSimple.h"', "")

    program = "#define HOST_TEST 1\n" + us_h + "\n" + us_c + "\n" + enc_h + "\n" + enc_c + "\n" + adc_h + "\n" + adc_c + """
#include <string.h>
static uint32_t next_ping[2] = {0xffffff00U, 1000U};
static int ping(uint8_t ch, uint16_t raw, uint16_t expected)
{
    uint16_t mm = 0U;
    uint32_t t = next_ping[ch];
    uint32_t us = (raw * 100U + 8U) / 17U;
    next_ping[ch] += 60U;
    if (Ultrasonic_PollAsyncMedianMmCh(ch,t,&mm) || us_ch[ch].state != US_STATE_WAIT_ECHO) return 0;
    Ultrasonic_OnEchoEdgeCh(ch,1U,10000U);
    Ultrasonic_OnEchoEdgeCh(ch,0U,10000U + 72U * us);
    if (!Ultrasonic_PollAsyncMedianMmCh(ch,t+24U,&mm) || mm != expected) return 0;
    if (Ultrasonic_PollAsyncMedianMmCh(ch,t+59U,&mm) || us_ch[ch].state != US_STATE_IDLE) return 0;
    return 1;
}

static int steady(uint8_t ch)
{
    int i;
    for (i=0; i<5; i++) if (!ping(ch,300,300)) return 0;
    return 1;
}
int main(int argc, char **argv)
{
    uint16_t mm = 0U;
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "us_async_ok")) {
        if (Ultrasonic_PollAsyncMm(100U, &mm) != 0U) return 1;
        Ultrasonic_OnEchoEdge(1U, 10000U);
        Ultrasonic_OnEchoEdge(0U, 10000U + 72U * 1000U);
        if (Ultrasonic_PollAsyncMm(105U, &mm) != 1U || mm != 170U) return 1;
        if (Ultrasonic_PollAsyncMm(120U, &mm) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "us_async_timeout")) {
        if (Ultrasonic_PollAsyncMm(200U, &mm) != 0U) return 1;
        if (Ultrasonic_PollAsyncMm(231U, &mm) != 0U) return 1;
        if (Ultrasonic_PollAsyncMm(260U, &mm) != 0U) return 1;
        Ultrasonic_OnEchoEdge(1U, 20000U);
        Ultrasonic_OnEchoEdge(0U, 20000U + 72U * 500U);
        if (Ultrasonic_PollAsyncMm(265U, &mm) != 1U || mm != 85U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "enc_irq")) {
        Encoder_ResetState(0U, 0U);
        enc_irq_delta = 3;
        if (Encoder_TakeIrqDelta() != 3) return 1;
        if (Encoder_TakeIrqDelta() != 0) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "adc_mv")) {
        if (AdcSimple_RawToMv(0U, 3300U) != 0U) return 1;
        if (AdcSimple_RawToMv(4095U, 3300U) != 3300U) return 1;
        if (AdcSimple_RawToMv(5000U, 3300U) != 3300U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "us_helpers")) {
        if (Ultrasonic_MmToCmInt(153U) != 15U || Ultrasonic_MmToCmDec1(153U) != 3U) return 1;
        if (Ultrasonic_MmToPercent(250U, 50U) != 50U || Ultrasonic_MmToPercent(600U, 50U) != 100U) return 1;
        if (Ultrasonic_IsFresh(100U, 500U) != 0U) return 1;
        Ultrasonic_PollAsyncMm(1000U, &mm);
        Ultrasonic_OnEchoEdge(1U, 10000U);
        Ultrasonic_OnEchoEdge(0U, 10000U + 72U * 1000U);
        if (Ultrasonic_PollAsyncMm(1005U, &mm) != 1U) return 1;
        if (Ultrasonic_IsFresh(1400U, 500U) != 1U) return 1;
        if (Ultrasonic_IsFresh(1600U, 500U) != 0U) return 1;
        Ultrasonic_ResetFilter();
        if (Ultrasonic_IsFresh(1400U, 500U) != 0U) return 1;
        if (Ultrasonic_UsToMmTemp(1000U, 20) != 172U) return 1;
        if (Ultrasonic_UsToMmTemp(1000U, 0) != 166U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "us_dual_alt_60ms")) {
        uint8_t ch = 9U;
        uint16_t d = 0U;
        if (Ultrasonic_PollDualAltMm(1000U, 60U, &ch, &d) != 0U) return 1;
        if (Ultrasonic_PollDualAltMm(1010U, 60U, &ch, &d) != 0U) return 1;
        Ultrasonic_OnEchoEdgeCh(0U, 1U, 10000U);
        Ultrasonic_OnEchoEdgeCh(0U, 0U, 10000U + 72U * 1000U);
        if (Ultrasonic_PollDualAltMm(1015U, 60U, &ch, &d) != 1U || ch != 0U || d != 170U) return 1;
        if (Ultrasonic_PollDualAltMm(1050U, 60U, &ch, &d) != 0U) return 1;
        if (Ultrasonic_PollDualAltMm(1065U, 60U, &ch, &d) != 0U) return 1;
        Ultrasonic_OnEchoEdgeCh(1U, 1U, 20000U);
        Ultrasonic_OnEchoEdgeCh(1U, 0U, 20000U + 72U * 2000U);
        if (Ultrasonic_PollDualAltMm(1070U, 60U, &ch, &d) != 1U || ch != 1U || d != 340U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "us_alternating") || !strcmp(argv[1], "us_dropouts") ||
        !strcmp(argv[1], "us_ramp")) {
        unsigned i, first = 0U;
        int drop = !strcmp(argv[1], "us_dropouts");
        int ramp = !strcmp(argv[1], "us_ramp");
        if (!steady(0)) return 1;
        for (i=0; i<24; i++) {
            uint32_t t = next_ping[0];
            uint32_t us, prior = us_ch[0].last_valid_ms;
            unsigned raw = drop ? 900U : ramp ? 390U + 90U*i : 650U + 81U*(i%2U);
            next_ping[0] += 60U;
            if (Ultrasonic_PollAsyncMedianMm(t,&mm)) return 1;
            if (drop && i%2U) {
                if (Ultrasonic_PollAsyncMedianMm(t+30U,&mm) || us_ch[0].candidate_mm) return 1;
                if (us_ch[0].last_valid_ms != prior) return 1;
                continue;
            }
            us = (raw * 100U + 8U) / 17U;
            Ultrasonic_OnEchoEdge(1U,0xfffffff0U);
            Ultrasonic_OnEchoEdge(0U,0xfffffff0U+us*72U);
            if (!Ultrasonic_PollAsyncMedianMm(t+24U,&mm)) return 1;
            if (us_ch[0].reject_cnt) {
                if (us_ch[0].last_valid_ms != prior || Ultrasonic_IsFresh(t+24U,59U)) return 1;
            } else if (!Ultrasonic_IsFresh(t+24U,0U)) return 1;
            if (mm != 300U && !first) first = i+1;
            if (i>=4 && mm<=300U) return 1;
        }
        return first != (drop || ramp ? 5U : 3U) || (ramp && mm < 2000U);
    }
    if (!strcmp(argv[1], "us_single_jump")) {
        if (!steady(0) || !ping(0,30,300) || !ping(0,300,300)) return 1;
        return !(ping(0,3000,300) && ping(0,300,300));
    }
    if (!strcmp(argv[1], "us_double_jump")) {
        if (!steady(0) || !ping(0,30,300) || !ping(0,3000,300) || !ping(0,300,300)) return 1;
        if (!ping(0,1100,300) || !ping(0,3800,300)) return 1;
        if (!Ultrasonic_IsFresh(next_ping[0]-36U,300U) || Ultrasonic_IsFresh(next_ping[0]-36U,119U)) return 1;
        if (!ping(0,300,300)) return 1;
        /* Below gate threshold, only the five-sample median protects both frames. */
        return !(ping(0,120,300) && ping(0,125,300) && ping(0,300,300));
    }
    if (!strcmp(argv[1], "us_step")) {
        if (!steady(0) || !ping(0,150,300) || !ping(0,150,300) || !ping(0,150,150)) return 1;
        if (!steady(1) || !ping(1,800,300) || !ping(1,800,800) || !ping(1,800,800)) return 1;
        return !(ping(1,300,800) && ping(1,380,380) && ping(0,150,150));
    }
    if (!strcmp(argv[1], "us_filter_reset")) {
        if (!steady(0) || !steady(1) || !ping(0,850,300)) return 1;
        Ultrasonic_ResetFilter();
        if (us_ch[0].reject_cnt || us_ch[0].candidate_mm || us_ch[0].last_out || us_ch[0].med_cnt || us_ch[0].has_valid) return 1;
        if (Ultrasonic_PollAsyncMedianMm(next_ping[0]-1U,&mm) || us_ch[0].state != US_STATE_IDLE) return 1;
        if (!ping(0,850,850) || !ping(0,800,800) || !ping(0,840,840) || !ping(0,820,820)) return 1;
        return !ping(1,30,300);
    }
    if (!strcmp(argv[1], "us_gap")) {
        uint32_t t;
        if (!steady(0) || !ping(0,800,300)) return 1;
        t = next_ping[0];
        Ultrasonic_PollAsyncMedianMm(t,&mm);
        Ultrasonic_PollAsyncMedianMm(t+30U,&mm);
        next_ping[0] += 60U;
        return !(ping(0,800,300) && ping(0,800,800));
    }
    if (!strcmp(argv[1], "us_median_spike")) {
        uint16_t vals[3] = {150U, 999U, 152U};
        uint32_t cyc_us[3] = {882U, 5876U, 894U};
        int i;
        for (i = 0; i < 3; i++) {
            uint32_t t = 2000U + (uint32_t)i * 70U;
            Ultrasonic_PollAsyncMedianMm(t, &mm);
            Ultrasonic_OnEchoEdge(1U, 10000U);
            Ultrasonic_OnEchoEdge(0U, 10000U + 72U * cyc_us[i]);
            if (Ultrasonic_PollAsyncMedianMm(t + 10U, &mm) != 1U) return 1;
            (void)vals;
        }
        if (mm != 152U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["us_async_ok", "us_async_timeout", "enc_irq", "adc_mv", "us_helpers", "us_median_spike", "us_dual_alt_60ms",
                                   "us_single_jump", "us_double_jump", "us_step", "us_filter_reset", "us_gap",
                                   "us_alternating", "us_dropouts", "us_ramp"])


def run_freqcap_tests() -> dict:
    fc_h = (KIT_DIR / "FreqCap.h").read_text(encoding="utf-8")
    fc_c = (KIT_DIR / "FreqCap.c").read_text(encoding="utf-8").replace('#include "FreqCap.h"', "")
    program = "#define HOST_TEST 1\n" + fc_h + "\n" + fc_c + """
#include <string.h>
int main(int argc, char **argv)
{
    uint32_t hz10 = 0U;
    uint16_t duty = 0U;
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "100hz_50")) {
        if (!FreqCap_Calc(10000U, 5000U, &hz10, &duty)) return 1;
        if (hz10 != 1000U || duty != 500U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "2khz_25")) {
        if (!FreqCap_Calc(500U, 125U, &hz10, &duty)) return 1;
        if (hz10 != 20000U || duty != 250U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "20khz_80")) {
        if (!FreqCap_Calc(50U, 40U, &hz10, &duty)) return 1;
        if (hz10 != 200000U || duty != 800U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "invalid")) {
        if (FreqCap_Calc(19U, 10U, &hz10, &duty)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "low_freq_1hz")) {
        if (!FreqCap_CalcEx(10000U, 10000U, 5000U, &hz10, &duty)) return 1;
        if (hz10 != 10U || duty != 500U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["100hz_50", "2khz_25", "20khz_80", "invalid", "low_freq_1hz"])


def run_oledui_tests() -> dict:
    ui_h = (KIT_DIR / "OledUi.h").read_text(encoding="utf-8")
    ui_c = (KIT_DIR / "OledUi.c").read_text(encoding="utf-8").replace('#include "OledUi.h"', "")
    stub = """#define HOST_TEST 1
#include <stdint.h>
#include <string.h>
static uint8_t vbuf[8][128];
static uint8_t sent_pages = 0U;
static uint8_t OLED_F8x16[95][16];
static uint8_t cmd_log[16];
static uint8_t cmd_cnt = 0U;
static void OLED_WriteCommand(uint8_t c) { if (cmd_cnt < 16U) cmd_log[cmd_cnt++] = c; }
static void OLED_GFX_Clear(void) { memset(vbuf, 0, sizeof(vbuf)); }
static void OLED_GFX_SetPixel(int16_t x, int16_t y, uint8_t c) {
    if (x < 0 || x >= 128 || y < 0 || y >= 64) return;
    if (c) vbuf[y / 8][x] |= (uint8_t)(1U << (y % 8));
    else vbuf[y / 8][x] &= (uint8_t)~(1U << (y % 8));
}
static void OLED_GFX_DrawLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint8_t d) {
    int16_t dx = x1 >= x0 ? x1 - x0 : x0 - x1, dy = y1 >= y0 ? y1 - y0 : y0 - y1;
    int16_t sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1, err = dx - dy, e2;
    uint16_t step = 0U;
    for (;;) {
        if (!d || (step & 1U) == 0U) OLED_GFX_SetPixel(x0, y0, 1U);
        step++;
        if (x0 == x1 && y0 == y1) break;
        e2 = err * 2;
        if (e2 > -dy) { err -= dy; x0 += sx; }
        if (e2 < dx) { err += dx; y0 += sy; }
    }
}
static void OLED_GFX_ShowString(uint8_t x, uint8_t y, const char *s) { (void)x; (void)y; (void)s; }
static void OLED_GFX_SendPage(uint8_t p) { (void)p; sent_pages++; }
"""
    program = stub + "\n" + ui_h + "\n" + ui_c + """
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    OledUi_Init();

    if (!strcmp(argv[1], "symbols")) {
        uint8_t i, j, before[OLED_SYM_COUNT][6];
        for (i=0; i<OLED_SYM_COUNT; i++) {
            OLED_GFX_Clear();
            OledUi_DrawSymbol6x8(1U,0U,i,0U);
            memcpy(before[i], &vbuf[0][1], 6);
            if (!memcmp(before[i], &vbuf[0][8], 6)) return 1;
            for (j=0;j<i;j++) if (!memcmp(before[i],before[j],6)) return 1;
            OledUi_DrawSymbol6x8(1U,0U,i,1U);
            for (j=0;j<6;j++) if ((before[i][j] ^ vbuf[0][1+j])!=255U) return 1;
        }
        OLED_GFX_Clear();
        OledUi_DrawSymbol6x8(0U,0U,255U,1U);
        OledUi_DrawSymbol6x8(127U,63U,OLED_SYM_UP,1U);
        return vbuf[0][0] || vbuf[7][127]!=128U || OLED_SYM_COUNT<23;
    }
    if (!strcmp(argv[1], "frame_lifecycle")) {
        uint8_t i;
        if (OledUi_IsBusy() != 0U) return 1;
        if (OledUi_BeginFrame() != 1U) return 1;
        OledUi_CommitFrame();
        if (OledUi_IsBusy() != 1U) return 1;
        if (OledUi_BeginFrame() != 0U) return 1;
        for (i = 0U; i < 8U; i++) OledUi_Service();
        if (sent_pages != 8U || OledUi_IsBusy() != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "invert_and_small")) {
        OledUi_BeginFrame();
        OledUi_DrawRowInvert(0U, "TOP");
        if (vbuf[0][0] != 0xFFU || vbuf[1][0] != 0xFFU) return 1;
        OledUi_ClearRect(0U, 0U, 128U, 16U);
        if (vbuf[0][0] != 0x00U) return 1;
        OledUi_DrawSmallRow(2U, "HI");
        if (vbuf[2][7] == 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "glyphs_and_bar")) {
        static const uint16_t g[2][16] = {
            {0xFFFF,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0},
            {0xFFFF,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0}
        };
        uint16_t w[4] = {0U, 50U, 100U, 50U};
        OledUi_BeginFrame();
        OledUi_DrawGlyphs16x16(0U, 0U, g, 2U);
        if ((vbuf[0][0] & 1U) == 0U || (vbuf[0][16] & 1U) == 0U) return 1;
        OledUi_DrawProgressBar(0U, 20U, 20U, 6U, 50U);
        OledUi_DrawWave(w, 4U, 100U);
        if ((vbuf[7][4] & 0x80U) == 0U) return 1;
        {
            static const uint8_t bmp[8] = {0x80U, 0x10U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U};
            OledUi_DrawBitmap(0U, 24U, 12U, 4U, bmp);
            if ((vbuf[3][0] & 1U) == 0U || (vbuf[3][11] & 1U) == 0U) return 1;
        }
        return 0;
    }
    if (!strcmp(argv[1], "big_circle_wave_hw")) {
        uint16_t w[4] = {0U, 0U, 0U, 0U};
        OLED_F8x16['0' - ' '][0] = 0x01U;
        OLED_F8x16['0' - ' '][8] = 0x80U;
        OledUi_BeginFrame();
        OledUi_DrawStr(10U, 5U, "0", 0U);
        if ((vbuf[5 / 8][10] & (1U << (5 % 8))) == 0U) return 1;
        if ((vbuf[20 / 8][10] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[5 / 8][11] & (1U << (5 % 8))) != 0U) return 1;

        OledUi_DrawBigStr(32U, 0U, "0", 0U);
        if ((vbuf[0][32] & 0x03U) != 0x03U || (vbuf[0][33] & 0x03U) != 0x03U) return 1;
        if ((vbuf[3][32] & 0xC0U) != 0xC0U || (vbuf[3][33] & 0xC0U) != 0xC0U) return 1;
        if ((vbuf[0][34] & 0x01U) != 0U) return 1;

        OledUi_DrawCircle(80, 20, 6U, 0U);
        if ((vbuf[20 / 8][86] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[20 / 8][74] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[26 / 8][80] & (1U << (26 % 8))) == 0U) return 1;
        if ((vbuf[14 / 8][80] & (1U << (14 % 8))) == 0U) return 1;
        if ((vbuf[20 / 8][80] & (1U << (20 % 8))) != 0U) return 1;

        OledUi_DrawCircle(104, 20, 4U, 1U);
        if ((vbuf[20 / 8][104] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[20 / 8][108] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[20 / 8][100] & (1U << (20 % 8))) == 0U) return 1;
        if ((vbuf[24 / 8][104] & (1U << (24 % 8))) == 0U) return 1;
        if ((vbuf[16 / 8][104] & (1U << (16 % 8))) == 0U) return 1;

        OledUi_DrawWaveEx(10U, 36U, 60U, 24U, w, 4U, 100U, 50U);
        if ((vbuf[47 / 8][11] & (1U << (47 % 8))) == 0U) return 1;
        if ((vbuf[47 / 8][12] & (1U << (47 % 8))) != 0U) return 1;
        if ((vbuf[47 / 8][13] & (1U << (47 % 8))) == 0U) return 1;
        if ((vbuf[36 / 8][10] & (1U << (36 % 8))) == 0U) return 1;
        if ((vbuf[59 / 8][69] & (1U << (59 % 8))) == 0U) return 1;

        OledUi_SetContrast(0x55U);
        OledUi_SetDisplayOn(0U);
        OledUi_SetDisplayOn(1U);
        OledUi_SetGlobalInvert(1U);
        OledUi_SetGlobalInvert(0U);
        if (cmd_cnt != 6U) return 1;
        if (cmd_log[0] != 0x81U || cmd_log[1] != 0x55U || cmd_log[2] != 0xAEU ||
            cmd_log[3] != 0xAFU || cmd_log[4] != 0xA7U || cmd_log[5] != 0xA6U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "layout_helpers_and_invert_bmp")) {
        static const uint16_t g[1][16] = {{0x8000U,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0}};
        static const uint8_t bmp[2] = {0x80U, 0x00U};
        OLED_F8x16['A' - ' '][0] = 0x7EU;
        OledUi_BeginFrame();
        OledUi_DrawPixel(5, 5, 1U);
        if ((vbuf[0][5] & (1U << 5)) == 0U) return 1;
        OledUi_DrawHLine(10U, 2U, 5U, 0U);
        if ((vbuf[0][10] & 0x04U) == 0U || (vbuf[0][14] & 0x04U) == 0U) return 1;
        OledUi_DrawVLine(20U, 2U, 4U, 0U);
        if ((vbuf[0][20] & 0x3CU) != 0x3CU) return 1;
        OledUi_DrawRoundRect(30U, 10U, 10U, 8U);
        if ((vbuf[10 / 8][30] & (1U << (10 % 8))) != 0U) return 1;
        if ((vbuf[10 / 8][31] & (1U << (10 % 8))) == 0U) return 1;
        OledUi_DrawVBar(50U, 10U, 8U, 12U, 50U);
        if ((vbuf[21 / 8][50] & (1U << (21 % 8))) == 0U) return 1;
        OledUi_DrawGrid(64U, 10U, 20U, 12U, 2U, 2U);
        OledUi_DrawGlyphs16x16Ex(0U, 16U, g, 1U, 1U);
        if ((vbuf[2][0] & 0x01U) != 0U || (vbuf[2][1] & 0x01U) == 0U) return 1;
        OledUi_DrawBitmapEx(20U, 16U, 8U, 2U, bmp, 1U);
        if ((vbuf[2][20] & 0x01U) != 0U || (vbuf[2][21] & 0x01U) == 0U) return 1;
        OledUi_DrawStrAlign(32U, OLED_UI_ALIGN_CENTER, 0U, "AA");
        OledUi_DrawSmallStrAlign(48U, OLED_UI_ALIGN_RIGHT, 0U, "A");
        OledUi_DrawBigStrAlign(0U, OLED_UI_ALIGN_LEFT, 0U, "A");
        OledUi_DrawSplitRow(0U, 1U, "L", "R");
        if (vbuf[0][0] != 0xFFU) return 1;
        OledUi_DrawSplitSmallRow(7U, 1U, "L", "R");
        if (vbuf[7][127] != 0xFFU) return 1;
        if (OledUi_CalcCenterX(28U) != 50U || OledUi_CalcCenterX(200U) != 0U) return 1;
        if (OledUi_CalcScrollTop(4U, 6U, 3U, 0U) != 2U) return 1;
        if (OledUi_CalcScrollTop(1U, 6U, 3U, 2U) != 1U) return 1;
        OledUi_DrawSplitBar(0U, 8U, 123U, 1U, "L", "R");
        if (vbuf[1][0] != 0xFFU || vbuf[2][122] != 0xFFU) return 1;
        OledUi_DrawScrollBar(125U, 8U, 48U, 1U, 3U, 5U);
        if (vbuf[3][126] != 0xFFU) return 1;
        OledUi_DrawArc(64, 56, 20U, 30, 150, 0U);
        {
            uint16_t ov[4] = {0U, 50U, 100U, 50U};
            OledUi_DrawWaveOverlay(4U, 36U, 60U, 24U, ov, 4U, 100U, 1U);
        }
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["symbols", "frame_lifecycle", "invert_and_small", "glyphs_and_bar", "big_circle_wave_hw", "layout_helpers_and_invert_bmp"])


def run_signal_tests() -> dict:
    stub = r"""
#define HOST_TEST 1
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef struct { uint32_t PSC,ARR,CNT,CCR1,CCR2,CCER,CCMR1,EGR,SR,DIER,CR1; } Timer;
typedef struct { uint32_t GPIO_Pin, GPIO_Mode, GPIO_Speed; } GPIO_InitTypeDef;
static Timer t2,t3;
static struct {uint32_t CCR,CMAR,CPAR,CNDTR;} channel;
static struct {uint32_t ISR,IFCR;} controller;
static uint32_t now,mask,hits,pins,clock_a;
#define TIM2 (&t2)
#define TIM3 (&t3)
#define DMA1 (&controller)
#define DMA1_Channel3 (&channel)
#define RCC_APB2PeriphClockCmd(x,y) (clock_a++)
#define RCC_APB1PeriphClockCmd(x,y) ((void)0)
#define RCC_AHBPeriphClockCmd(x,y) ((void)0)
#define GPIO_Init(x,y) (pins |= (y)->GPIO_Pin)
#define TIM_DeInit(x) memset(x,0,sizeof(Timer))
#define NVIC_ClearPendingIRQ(x) ((void)0)
#define NVIC_SetPriority(x,y) ((void)0)
#define NVIC_EnableIRQ(x) ((void)0)
#define __get_PRIMASK() mask_state()
static uint32_t mask_state(void) {return mask;}
static void __disable_irq(void) {mask=1;}
static void __set_PRIMASK(uint32_t m) {mask=m;}
#define __DMB() ((void)0)
#define Tick_GetMs() now_state()
static uint32_t now_state(void) {return now;}
enum { GPIO_Mode_IPD,GPIO_Mode_AF_PP,GPIO_Speed_2MHz,GPIO_Speed_50MHz,
 GPIO_Pin_0=1,GPIO_Pin_1=2,GPIO_Pin_6=64,TIM_CCMR1_CC1S_0=1,TIM_CCMR1_CC2S_0=256,
 TIM_CCER_CC1E=1,TIM_CCER_CC2E=16,TIM_EGR_UG=1,TIM_DIER_UIE=1,TIM_DIER_CC1IE=2,
 TIM_DIER_CC2IE=4,TIM_CR1_CEN=1,TIM_SR_CC1IF=2,TIM_SR_CC2IF=4,TIM_SR_UIF=1,
 TIM_SR_CC1OF=512,TIM_SR_CC2OF=1024,DMA_IFCR_CGIF3=256,TIM_CCMR1_OC1M_1=32,
 TIM_CCMR1_OC1M_2=64,TIM_CCMR1_OC1PE=8,DMA_CCR1_MINC=128,DMA_CCR1_PSIZE_0=256,
 DMA_CCR1_MSIZE_0=1024,DMA_CCR1_DIR=16,DMA_CCR1_TCIE=2,DMA_CCR1_TEIE=8,
 DMA_CCR1_EN=1,TIM_DIER_UDE=256,DMA_ISR_TEIF3=2048,DMA_ISR_TCIF3=512,
 TIM_CR1_OPM=8,TIM_CCMR1_OC1M=112 };
#define OK(x) do { if (!(x)) {fprintf(stderr,"line %d: %s",__LINE__,#x);return 1;} } while(0)
"""
    program = stub
    for mod in ("DualCap", "PulseGen", "SoftTimer", "CmdParser"):
        program += (KIT_DIR / (mod + ".h")).read_text(encoding="utf-8").replace('#include "stm32f10x.h"', "") + "\n"
        source = (KIT_DIR / (mod + ".c")).read_text(encoding="utf-8")
        program += "\n".join(s for s in source.splitlines() if not s.startswith('#include "')) + "\n"
    program += r"""
static void hit(void) { hits++; }
static void edge(uint32_t sr,uint16_t a,uint16_t b,uint16_t cnt) {
    t2.SR=sr; t2.CCR1=a; t2.CCR2=b; t2.CNT=cnt; DualCap_IRQHandler();
}
int main(int argc, char **argv) {
    DualCapResult r;
    HoldGate g={0};
    HexWindow w={0};
    uint8_t stream[]={0,0xaa,0x11,0xaa,0x11,0,0xbb,0xaa,0x13,0,0xbd};
    unsigned i,n,k;
    if (!strcmp(argv[1],"window")) {
        for (i=0;i<sizeof(stream);i++)
            OK(HexWindow_Feed(&w,stream[i],0xaa,4,HEX_CHECK_SUM8)==(i==6 || i==10));
        OK(w.data[1]==0x13 && !w.used);
        OK(!HexWindow_Feed(&w,0xaa,0xaa,35,HEX_CHECK_SUM8));
        OK(!HexWindow_Feed(&w,0xaa,0xaa,3,HEX_CHECK_XOR8));
        OK(!HexWindow_Feed(&w,0xaa,0xaa,3,HEX_CHECK_XOR8));
        OK(HexWindow_Feed(&w,0,0xaa,3,HEX_CHECK_XOR8));
        return 0;
    }
    if (!strcmp(argv[1],"hold")) {
        OK(!HoldGate_Update(&g,80,80,50,1,500));
        OK(!HoldGate_Update(&g,79,80,50,500,500));
        OK(!HoldGate_Update(&g,80,80,50,0xfffffff0U,500));
        OK(!HoldGate_Update(&g,81,80,50,483,500));
        OK(HoldGate_Update(&g,81,80,50,484,500));
        OK(HoldGate_Update(&g,51,80,50,500,500));
        OK(!HoldGate_Update(&g,50,80,50,501,500));
        OK(HoldGate_Update(&g,80,80,50,502,0));
        return 0;
    }
    mask=1;
    OK(!PulseGen_Burst(20,400,1) && !DualCap_Init(1234,500));
    OK(DualCap_Init(72000000,500) && t2.PSC==71 && pins==3 && clock_a && mask);
    DualCap_SetAHook(hit);
    mask=0;
    if (!strcmp(argv[1],"phase")) {
        OK(!DualCap_Read(&r) && r.a_lost && r.b_lost);
        edge(6,100,101,102); edge(6,8100,8101,8102);
        OK(DualCap_Read(&r) && r.P_x10==0 && r.dt_us==1 && hits==2);
        edge(6,16100,16110,16112);
        OK(DualCap_Read(&r) && r.P_x10==5 && r.dt_us==10);
        edge(6,24100,24090,24105);
        OK(DualCap_Read(&r) && r.P_x10==-5 && r.dt_us==-10 && r.a_hz_x10==1250);
        edge(6,32100,28100,32110);
        OK(DualCap_Read(&r) && r.dt_us==4000 && r.P_x10==1800);
        edge(6,40100,33100,40110);
        OK(DualCap_Read(&r) && r.dt_us==1000 && r.P_x10==450 && r.b_hz_x10==2000);
        OK(DualCap_WrapPhase(-1800)==1800 && DualCap_WrapPhase(1801)==-1799);
        return 0;
    }
    if (!strcmp(argv[1],"low_frequency")) {
        OK(DualCap_Init(72000000,12000));
        edge(6,1,2,4);
        for (i=0;i<152;i++) edge(1,0,0,0);
        now=10000U;
        edge(6,38529,38530,38531);
        OK(DualCap_Read(&r) && r.a_period_us==10000000U && r.a_hz_x10==1 && r.b_hz_x10==1);
        return 0;
    }
    if (!strcmp(argv[1],"wrap_loss")) {
        cap_base=0xffff0000U; now=0xfffffff0U;
        edge(6,55436,55636,55637); edge(7,65436,100,101);
        OK(DualCap_Read(&r) && r.dt_us==200 && r.a_hz_x10==1000 && r.P_x10==72);
        now=483; edge(2,9900,0,9902);
        OK(DualCap_Read(&r) && r.a_period_us==10000);
        now=484; OK(!DualCap_Read(&r) && r.b_lost && !r.a_lost && !r.P_x10 && !r.b_hz_x10);
        edge(4,0,10100,10101); OK(!DualCap_Read(&r));
        edge(4,0,20100,20101); OK(DualCap_Read(&r));
        edge(6|TIM_SR_CC1OF,29900,30100,30105); OK(!DualCap_Read(&r) && r.a_lost);
        OK(DualCap_Init(72000000,100) && !cap_hook && !DualCap_Read(&r) && !mask);
        return 0;
    }
    OK(!PulseGen_Init(72000000,0) && !PulseGen_Init(72000000,333333));
    OK(PulseGen_Init(72000000,1000000) && t3.PSC==71 && pins==67 && clock_a==2);
    if (!strcmp(argv[1],"burst")) {
        OK(!PulseGen_Burst(0,400,2) && !PulseGen_Burst(200,1000,2));
        OK(!PulseGen_Burst(1,400,1) && !PulseGen_Burst(200,400,0) && !PulseGen_Burst(200,400,257));
        for (n=1;n<=256;n++) {
            OK(PulseGen_Burst(200,400,(uint16_t)n) && PulseGen_Busy() && !mask);
            OK(!PulseGen_Burst(2000,300,3) && !PulseGen_OneShot(1));
            OK(t3.ARR==4999 && t3.CNT==4999 && t3.CCR1==2000 && channel.CNDTR==n);
            OK(t3.DIER==TIM_DIER_UDE && (channel.CCR & DMA_CCR1_MINC) && (t3.CCMR1 & TIM_CCMR1_OC1PE));
            for (k=0;k<n;k++) {
                OK(t3.CCR1==2000);
                t3.CCR1=pulse_next[k];
            }
            controller.ISR=DMA_ISR_TCIF3; PulseGen_DMA_IRQHandler();
            OK(!t3.CCR1 && !channel.CCR && (t3.CR1 & TIM_CR1_OPM) && PulseGen_Busy());
            t3.CR1 &= ~TIM_CR1_CEN;
        }
        OK(PulseGen_Burst(2000,300,3) && t3.ARR==499 && t3.CCR1==150);
        controller.ISR=DMA_ISR_TEIF3; PulseGen_DMA_IRQHandler();
        OK(!PulseGen_Busy() && !t3.CCR1);
        return 0;
    }
    if (!strcmp(argv[1],"oneshot")) {
        OK(PulseGen_OneShot(65535) && t3.ARR==65535 && t3.CCR1==1 && t3.CCMR1==112);
        OK(t3.CR1==9 && !PulseGen_OneShot(5) && PulseGen_OneShot(0));
        OK(!PulseGen_Busy() && !t3.CCR1 && t3.EGR==TIM_EGR_UG && !channel.CCR);
        OK(PulseGen_Burst(1000,500,2)); PulseGen_Stop();
        OK(!t3.CCR1 && !t3.DIER && !channel.CCR && !mask);
        OK(PulseGen_Init(72000000,2000000) && t3.PSC==35 && !PulseGen_Busy());
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["phase", "low_frequency", "wrap_loss", "burst", "oneshot", "hold", "window"])


def run_peripheral_tests() -> dict:
    # Exercise production (non-HOST_TEST) branches with SPL register stubs.
    program = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%s", #x); return 1; } } while (0)
typedef uint32_t GPIO_TypeDef;
typedef struct { uint32_t GPIO_Pin, GPIO_Mode, GPIO_Speed; } GPIO_InitTypeDef;
typedef struct { uint32_t TIM_Prescaler, TIM_Period, TIM_CounterMode; } TIM_TimeBaseInitTypeDef;
typedef struct { uint32_t TIM_OCMode, TIM_OCPolarity, TIM_OutputState, TIM_Pulse; } TIM_OCInitTypeDef;
typedef int IRQn_Type;
enum { EXTI0_IRQn, EXTI1_IRQn, EXTI2_IRQn, EXTI3_IRQn, EXTI4_IRQn, EXTI9_5_IRQn, EXTI15_10_IRQn };
enum { GPIO_Mode_IPU, GPIO_Mode_Out_OD, GPIO_Mode_Out_PP, GPIO_Mode_AF_PP,
       GPIO_Mode_IN_FLOATING, GPIO_Speed_2MHz, GPIO_Speed_50MHz, TIM_CounterMode_Up,
       TIM_OCMode_PWM1, TIM_OCPolarity_High, TIM_OutputState_Disable };
static uint32_t a, b, c, keys, writes, host_ccr, loaded, ug, pin_writes;
static uint32_t host_mask, unsafe, enabled, last_pr, SystemCoreClock = 72000000U;
static struct { uint32_t IMR, PR, RTSR, FTSR; } exti;
static struct { uint32_t EXTICR[4]; } afio;
#define EXTI (&exti)
#define AFIO (&afio)
#define GPIOA (&a)
#define GPIOB (&b)
#define GPIOC (&c)
#define GPIO_Pin_6 64U
#define Bit_SET 1
#define Bit_RESET 0
#define GPIO_SetBits(p,x) (*(p) |= (x), pin_writes++)
#define GPIO_ResetBits(p,x) (*(p) &= ~(x), pin_writes++)
#define GPIO_ReadInputDataBit(p,x) ((a & 1U) == 0U && ((x) & keys) ? 0 : 1)
#define GPIO_Init(p,g) ((void)0)
#define RCC_APB2PeriphClockCmd(a,b) ((void)0)
#define RCC_APB1PeriphClockCmd(a,b) ((void)0)
#define Delay_us(t) ((void)0)
#define __get_PRIMASK() host_mask
#define __disable_irq() (host_mask = 1U)
#define __enable_irq() (host_mask = 0U)
#define __set_PRIMASK(m) (last_pr = EXTI->PR, host_mask = (m))
static unsigned priority, priorities[7];
static struct { uint32_t ISER[1]; } nvic;
#define NVIC (&nvic)
#define NVIC_GetPriority(n) priorities[n]
#define NVIC_GetPriorityGrouping() 5U
#define NVIC_EncodePriority(g,p,s) ((g)==5U ? ((p)*4U+(s)) : 255U)
#define NVIC_SetPriority(n,p) (priorities[n]=priority=(p))
static void NVIC_EnableIRQ(int n) {
    /* Inject pending on enable. PR records the final W1C mask. */
    if (!host_mask) unsafe++;
    enabled++;
    NVIC->ISER[0] |= 1U << n;
    EXTI->PR = 0xFFFFU;
}
#define TIM_DeInit(t) ((void)0)
#define TIM_InternalClockConfig(t) ((void)0)
#define TIM_TimeBaseStructInit(p) ((void)0)
#define TIM_TimeBaseInit(t,p) ((void)0)
#define TIM_OCStructInit(p) ((void)0)
#define TIM_OC1Init(t,p) (host_ccr = (p)->TIM_Pulse)
#define TIM_OC1PreloadConfig(t,e) ((void)0)
#define TIM_ARRPreloadConfig(t,e) ((void)0)
#define TIM_ClearFlag(t,f) ((void)0)
#define TIM_CCxCmd(t,c,e) ((void)0)
#define TIM_Cmd(t,e) ((void)0)
#define TIM_SetCompare1(t,v) (host_ccr = (v), writes++)
#define TIM_GenerateEvent(t,e) (loaded = host_ccr, ug++)
"""
    for name in ("Encoder", "Ultrasonic", "Motor", "KeyMatrix"):
        h = (KIT_DIR / (name + ".h")).read_text(encoding="utf-8")
        c = (KIT_DIR / (name + ".c")).read_text(encoding="utf-8")
        program += h.replace('#include "stm32f10x.h"', "") + "\n"
        c = c.replace(f'#include "{name}.h"', "").replace('#include "Delay.h"', "")
        c = c.replace("CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;", "")
        c = c.replace("*(volatile uint32_t *)0xE0001000 |= 1U;", "")
        program += c + "\n"
    program += r"""
int main(int argc, char **argv) {
    unsigned prior, i, step, n, high, before;
    KeyMatrixPin rows[4] = {{GPIOA,1},{GPIOA,2},{GPIOA,4},{GPIOA,8}};
    KeyMatrixPin cols[4] = {{GPIOB,1},{GPIOB,2},{GPIOB,4},{GPIOB,8}};
    if (!strcmp(argv[1], "encoder_preserves_echo")) {
        Ultrasonic_Init(GPIOB,8192U,GPIOB,16384U);
        CHECK(Ultrasonic_EnableExti() && priorities[EXTI15_10_IRQn]==4U);
        Encoder_Init(GPIOB,2048U,GPIOB,4096U);
        CHECK(Encoder_EnableExti() && priorities[EXTI15_10_IRQn]==4U);
        priorities[EXTI2_IRQn]=2U;
        Encoder_Init(GPIOA,4U,GPIOA,8U);
        CHECK(Encoder_EnableExti() && priorities[EXTI2_IRQn]==2U && priorities[EXTI3_IRQn]==15U);
        EXTI->IMR |= 512U; /* EXTI9 already uses the shared IRQ at priority zero. */
        Encoder_Init(GPIOA,128U,GPIOA,256U);
        CHECK(Encoder_EnableExti() && priorities[EXTI9_5_IRQn]==0U);
        return 0;
    }
    if (!strcmp(argv[1], "exti_shared")) {
        for (prior = 0; prior <= 1; prior++) {
            host_mask = prior;
            Encoder_Init(GPIOA,128,GPIOA,256);
            enc_irq_delta = 12;
            CHECK(Encoder_EnableExti() && !unsafe && host_mask == prior);
            CHECK(enc_exti_en && !enc_irq_delta && last_pr == 384U);
            CHECK(!Encoder_EnableExti() && host_mask == prior);
            Ultrasonic_Init(GPIOB,8192,GPIOB,512);
            us_ch[0].state = US_STATE_READY;
            CHECK(Ultrasonic_EnableExti() && !unsafe && host_mask == prior);
            CHECK(us_ch[0].exti_en && !us_ch[0].state && last_pr == 512U);
            CHECK(EXTI->IMR == 896U && enabled == 3U*(prior+1U) && priority == 4U);
            EXTI->PR = 0xffffU;
            keys = 512U;
            us_trigger_ch(&us_ch[0], 100U);
            CHECK(EXTI->PR == 512U && us_ch[0].state == US_STATE_WAIT_ECHO && host_mask == prior);
            keys = 0U;
            Ultrasonic_InitCh(1,GPIOB,4096,GPIOB,128);
            CHECK(!Ultrasonic_EnableExtiCh(1) && host_mask == prior);
        }
        return 0;
    }
    if (!strcmp(argv[1], "motor_pwm")) {
        for (step=250; step<=20000; step *= (step==250 ? 4 : 20)) {
            Motor_Init(72000000U,GPIOB,1,GPIOB,2);
            ug = writes = high = 0;
            for (i=0; i<100000; i+=step) {
                Motor_SetSpeed(50);
                for (n=0; n<step; n++) {
                    if ((i+n)%1000U == 0U) loaded=host_ccr;
                    if (36U*((i+n)%1000U) < loaded) high++;
                }
            }
            CHECK(high==50000U && ug==0 && writes==1 && b==1);
        }
        before=pin_writes;
        Motor_SetSpeed(60);
        CHECK(!ug && host_ccr==21600 && pin_writes==before);
        Motor_SetSpeed(-60);
        CHECK(ug==1 && loaded==0 && host_ccr==21600 && b==2);
        Motor_SetSpeed(-40);
        CHECK(ug==1 && host_ccr==14400);
        Motor_SetSpeed(0); Motor_SetSpeed(0);
        CHECK(ug==2 && !loaded && !host_ccr && !b);
        Motor_SetSpeed(30); Motor_Brake(); Motor_SetSpeed(30);
        CHECK(b==1 && host_ccr==10800);
        Motor_Coast(); Motor_SetSpeed(30);
        CHECK(b==1 && host_ccr==10800);
        Motor_Coast(); Motor_SetSpeed(0);
        CHECK(!b && !host_ccr && !loaded);
        return 0;
    }
    if (!strcmp(argv[1], "matrix_multi")) {
        KeyMatrix_Init(rows,cols);
        CHECK(KeyMatrix_ScanRaw()==0);
        keys=1; CHECK(KeyMatrix_ScanRaw()==1);
        keys=3; CHECK(KeyMatrix_ScanRaw()==0 && !KeyMatrix_PollKey(5));
        keys=1; CHECK(!KeyMatrix_PollChar(10) && !KeyMatrix_PollChar(35));
        keys=0; CHECK(!KeyMatrix_PollKey(40));
        keys=2; CHECK(!KeyMatrix_PollChar(45) && KeyMatrix_PollChar(65)=='2');
        keys=3; CHECK(!KeyMatrix_PollChar(70) && !KeyMatrix_GetHeldKey());
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["exti_shared", "motor_pwm", "matrix_multi", "encoder_preserves_echo"])


def run_keymatrix_tests() -> dict:
    km_h = (KIT_DIR / "KeyMatrix.h").read_text(encoding="utf-8")
    km_c = (KIT_DIR / "KeyMatrix.c").read_text(encoding="utf-8").replace('#include "KeyMatrix.h"', "")
    program = "#define HOST_TEST 1\n" + km_h + "\n" + km_c + """
int main(int argc, char **argv)
{
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "debounce_and_edge")) {
        if (KeyMatrix_FeedRaw(5U, 100U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(5U, 119U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(5U, 120U) != 5U) return 1;
        if (KeyMatrix_FeedRaw(5U, 200U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(0U, 210U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(0U, 230U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(6U, 240U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(6U, 260U) != 6U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "wrap_and_map")) {
        static const char custom[16] = "ABCDEFGHIJKLMNOP";
        if (KeyMatrix_KeyToChar(1U) != '1' || KeyMatrix_KeyToChar(16U) != 'D' || KeyMatrix_KeyToChar(0U) != '\\0') return 1;
        KeyMatrix_SetKeyMap(custom);
        if (KeyMatrix_KeyToChar(1U) != 'A' || KeyMatrix_KeyToChar(16U) != 'P') return 1;
        if (KeyMatrix_FeedRaw(3U, 0xFFFFFFF0U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(3U, 0x00000010U) != 3U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "fast_switch_no_drop")) {
        if (KeyMatrix_FeedRaw(5U, 100U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(5U, 120U) != 5U) return 1;
        if (KeyMatrix_FeedRaw(0U, 130U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(6U, 140U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(6U, 160U) != 6U) return 1;
        if (KeyMatrix_FeedRaw(6U, 200U) != 0U) return 1;
        if (KeyMatrix_GetHeldKey() != 6U || KeyMatrix_GetHeldChar() != '5') return 1;
        if (KeyMatrix_FeedRaw(0U, 210U) != 0U) return 1;
        if (KeyMatrix_FeedRaw(0U, 230U) != 0U) return 1;
        if (KeyMatrix_GetHeldKey() != 0U || KeyMatrix_GetHeldChar() != 0) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["debounce_and_edge", "wrap_and_map", "fast_switch_no_drop"])


def run_uart2_tests() -> dict:
    u2_h = (KIT_DIR / "Uart2.h").read_text(encoding="utf-8")
    u2_c = (KIT_DIR / "Uart2.c").read_text(encoding="utf-8").replace('#include "Uart2.h"', "")
    program = "#define HOST_TEST 1\n" + u2_h + "\n" + u2_c + """
int main(int argc, char **argv)
{
    uint8_t b;
    uint16_t i;
    if (argc != 2) return 2;
    Uart2_Init(9600U);

    if (!strcmp(argv[1], "tx_rx_ring")) {
        static const uint8_t raw[4] = {0xAAU, 0x00U, 0x55U, 0x0DU};
        uint8_t out[4];
        if (!Uart2_SendBytes(raw, 4U)) return 1;
        for (i = 0U; i < 4U; i++) {
            if (!Uart2_TestPopTx(&out[i]) || out[i] != raw[i]) return 1;
        }
        if (!Uart2_Printf("V=%d", 42)) return 1;
        if (!Uart2_TestPopTx(&b) || b != 'V') return 1;
        Uart2_TestFeedRx('O');
        Uart2_TestFeedRx('K');
        if (Uart2_RxAvailable() != 2U) return 1;
        if (!Uart2_GetRxByte(&b) || b != 'O') return 1;
        if (!Uart2_GetRxByte(&b) || b != 'K') return 1;
        if (Uart2_RxAvailable() != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "overflow_drop")) {
        uint8_t big[256];
        memset(big, 'A', sizeof(big));
        if (Uart2_SendBytes(big, 256U) != 0U || Uart2_GetDropCount() != 1U) return 1;
        for (i = 0U; i < 260U; i++) Uart2_TestFeedRx((uint8_t)(i & 0xFFU));
        if (Uart2_GetRxDropCount() != 5U || Uart2_RxAvailable() != 255U) return 1;
        for (i = 0U; i < 255U; i++) {
            if (!Uart2_GetRxByte(&b) || b != (uint8_t)(i & 0xFFU)) return 1;
        }
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["tx_rx_ring", "overflow_drop"])


def run_adcsimple_tests() -> dict:
    stub = """#define HOST_TEST 1
#include <stdint.h>
#include <string.h>
typedef int GPIO_TypeDef;
static int host_gpio_a, host_gpio_b, host_gpio_c;
#define GPIOA (&host_gpio_a)
#define GPIOB (&host_gpio_b)
#define GPIOC (&host_gpio_c)
#define GPIO_Pin_0  0x0001U
#define GPIO_Pin_1  0x0002U
#define GPIO_Pin_4  0x0010U
#define GPIO_Pin_7  0x0080U
#define GPIO_Pin_8  0x0100U
#define GPIO_Pin_12 0x1000U
#define GPIO_Pin_13 0x2000U
"""
    adc_h = (KIT_DIR / "AdcSimple.h").read_text(encoding="utf-8").replace('#include "stm32f10x.h"', stub)
    adc_c = (KIT_DIR / "AdcSimple.c").read_text(encoding="utf-8").replace('#include "AdcSimple.h"', "")
    program = adc_h + "\n" + adc_c + """
int main(int argc, char **argv)
{
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "pin_map_and_bounds")) {
        uint8_t ch = 0U;
        if (!AdcSimple_PinToChannel(GPIOA, GPIO_Pin_0, &ch) || ch != 0U) return 1;
        if (!AdcSimple_PinToChannel(GPIOA, GPIO_Pin_7, &ch) || ch != 7U) return 1;
        if (!AdcSimple_PinToChannel(GPIOB, GPIO_Pin_0, &ch) || ch != 8U) return 1;
        if (!AdcSimple_PinToChannel(GPIOB, GPIO_Pin_1, &ch) || ch != 9U) return 1;
        if (AdcSimple_PinToChannel(GPIOA, GPIO_Pin_8, &ch)) return 1;
        if (AdcSimple_PinToChannel(GPIOB, GPIO_Pin_12, &ch)) return 1;
        if (AdcSimple_PinToChannel(GPIOC, GPIO_Pin_13, &ch)) return 1;
        if (AdcSimple_PinToChannel(GPIOA, GPIO_Pin_0 | GPIO_Pin_1, &ch)) return 1;
        if (AdcSimple_PinToChannel(0, GPIO_Pin_0, &ch)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "scale_and_dec")) {
        if (AdcSimple_RawToMv(0U, 3300U) != 0U || AdcSimple_RawToMv(4095U, 3300U) != 3300U) return 1;
        if (AdcSimple_RawToPct(0U) != 0U || AdcSimple_RawToPct(2048U) != 50U || AdcSimple_RawToPct(4095U) != 100U || AdcSimple_RawToPct(5000U) != 100U) return 1;
        if (AdcSimple_MvToDec1(2996U) != 30U || AdcSimple_MvToDec1(3249U) != 32U) return 1;
        if (AdcSimple_MvToDec2(2996U) != 300U || AdcSimple_MvToDec2(3285U) != 329U) return 1;
        if (AdcSimple_ScaleDividerMv(1000U, 10000U, 10000U) != 2000U) return 1;
        if (AdcSimple_ScaleDividerMv(2000U, 30000U, 10000U) != 8000U) return 1;
        if (AdcSimple_ScaleDividerMv(1000U, 10000U, 0U) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "map_vdda_temp")) {
        uint16_t vdda;
        if (AdcSimple_MapLinear(1500, 0, 3000, 0, 100) != 50) return 1;
        if (AdcSimple_MapLinear(1650, 3000, 300, 0, 100) != 50) return 1;
        if (AdcSimple_MapLinear(-10, 0, 3000, 10, 90) != 10) return 1;
        if (AdcSimple_MapLinear(5000, 0, 3000, 10, 90) != 90) return 1;
        if (AdcSimple_MapLinear(100, 500, 500, 42, 99) != 42) return 1;
        vdda = AdcSimple_CalcVddaMv(1489U);
        if (vdda < 3298U || vdda > 3302U) return 1;
        if (AdcSimple_CalcVddaMv(500U) != 0U) return 1;
        if (AdcSimple_CalcChipTempC10(1430U) != 250) return 1;
        if (AdcSimple_CalcChipTempC10(1387U) != 350) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "filter_and_hyst")) {
        AdcFilter f;
        AdcHyst h;
        int32_t y;
        AdcFilter_Init(&f, 2U);
        if (AdcFilter_Update(&f, 1000) != 1000) return 1;
        y = AdcFilter_Update(&f, 2000);
        if (y != 1250) return 1;
        AdcFilter_Reset(&f);
        if (AdcFilter_Update(&f, 500) != 500) return 1;

        AdcHyst_Init(&h, 1200, 1000, 0U);
        if (AdcHyst_Update(&h, 1100) != 0U) return 1;
        if (AdcHyst_Update(&h, 1200) != 1U) return 1;
        if (AdcHyst_Update(&h, 1100) != 1U) return 1;
        if (AdcHyst_Update(&h, 1000) != 0U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["pin_map_and_bounds", "scale_and_dec", "map_vdda_temp", "filter_and_hyst"])


def run_buzzer_tests() -> dict:
    stub = """#define HOST_TEST 1
#include <stdint.h>
#include <string.h>
typedef int GPIO_TypeDef;
static int host_gpio_a, host_gpio_b, host_gpio_c;
#define GPIOA (&host_gpio_a)
#define GPIOB (&host_gpio_b)
#define GPIOC (&host_gpio_c)
#define GPIO_Pin_0  0x0001U
#define GPIO_Pin_1  0x0002U
#define GPIO_Pin_2  0x0004U
#define GPIO_Pin_3  0x0008U
#define GPIO_Pin_4  0x0010U
#define GPIO_Pin_5  0x0020U
#define GPIO_Pin_6  0x0040U
#define GPIO_Pin_7  0x0080U
#define GPIO_Pin_8  0x0100U
#define GPIO_Pin_13 0x2000U
"""
    bz_h = (KIT_DIR / "Buzzer.h").read_text(encoding="utf-8")
    bz_c = (KIT_DIR / "Buzzer.c").read_text(encoding="utf-8").replace('#include "Buzzer.h"', "")
    program = stub + "\n" + bz_h + "\n" + bz_c + """
int main(int argc, char **argv)
{
    uint8_t tim = 0U, ch = 0U;
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "pin_map_and_block")) {
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_0, &tim, &ch) || tim != 2U || ch != 1U) return 1;
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_1, &tim, &ch) || tim != 2U || ch != 2U) return 1;
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_2, &tim, &ch) || tim != 2U || ch != 3U) return 1;
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_3, &tim, &ch) || tim != 2U || ch != 4U) return 1;
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_6, &tim, &ch) || tim != 3U || ch != 1U) return 1;
        if (!Buzzer_PinToTimCh(GPIOA, GPIO_Pin_7, &tim, &ch) || tim != 3U || ch != 2U) return 1;
        if (!Buzzer_PinToTimCh(GPIOB, GPIO_Pin_0, &tim, &ch) || tim != 3U || ch != 3U) return 1;
        if (!Buzzer_PinToTimCh(GPIOB, GPIO_Pin_1, &tim, &ch) || tim != 3U || ch != 4U) return 1;
        if (Buzzer_PinToTimCh(GPIOB, GPIO_Pin_5, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOB, GPIO_Pin_6, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOB, GPIO_Pin_7, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOB, GPIO_Pin_8, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOA, GPIO_Pin_4, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOA, GPIO_Pin_8, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOC, GPIO_Pin_13, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(GPIOA, GPIO_Pin_0 | GPIO_Pin_1, &tim, &ch)) return 1;
        if (Buzzer_PinToTimCh(0, GPIO_Pin_6, &tim, &ch)) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "notes")) {
        if (Buzzer_NoteToHz(1U) != 131U || Buzzer_NoteToHz(3U) != 165U || Buzzer_NoteToHz(0U) != 0U || Buzzer_NoteToHz(8U) != 0U) return 1;
        if (Buzzer_NoteToHzHigh(1U) != 1047U || Buzzer_NoteToHzHigh(5U) != 1568U || Buzzer_NoteToHzHigh(0U) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "beep_oneshot_and_wrap")) {
        Buzzer_Beep(2680U, 100U, 0xFFFFFFC0U);
        if (Buzzer_IsBeeping() != 1U || last_buzzer_hz != 2680U || last_buzzer_duty != 50U) return 1;
        Buzzer_Service(0xFFFFFFF0U);
        if (Buzzer_IsBeeping() != 1U) return 1;
        Buzzer_Service(0x00000024U);
        if (Buzzer_IsBeeping() != 0U || last_buzzer_duty != 0U) return 1;
        Buzzer_Beep(1500U, 200U, 1000U);
        if (Buzzer_IsBeeping() != 1U) return 1;
        Buzzer_SetTone(0U, 0U);
        if (Buzzer_IsBeeping() != 0U || last_buzzer_duty != 0U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["pin_map_and_block", "notes", "beep_oneshot_and_wrap"])


def run_key_tests() -> dict:
    key_h = (KIT_DIR / "Key.h").read_text(encoding="utf-8")
    key_c = (KIT_DIR / "Key.c").read_text(encoding="utf-8").replace('#include "Key.h"', "")
    program = "#define HOST_TEST 1\n" + key_h + "\n" + key_c + """
static int dummy_gpio_a, dummy_gpio_b;
#define GPIOA (&dummy_gpio_a)
#define GPIOB (&dummy_gpio_b)
#define GPIO_Pin_5 0x0020U
#define GPIO_Pin_7 0x0080U
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    Key_TestResetAll();

    if (!strcmp(argv[1], "debounce_and_edge")) {
        Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
        Key_TestSetRaw(0U, 1U);
        if (Key_PollPressed(0U, 100U) != 0U) return 1;
        if (Key_PollPressed(0U, 119U) != 0U) return 1;
        if (Key_PollPressed(0U, 120U) != 1U) return 1;
        if (Key_PollPressed(0U, 150U) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "boot_held_guard")) {
        Key_TestSetRaw(0U, 1U);
        Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
        if (Key_PollPressed(0U, 100U) != 0U) return 1;
        if (Key_PollPressed(0U, 200U) != 0U) return 1;
        Key_TestSetRaw(0U, 0U);
        if (Key_PollPressed(0U, 210U) != 0U) return 1;
        Key_TestSetRaw(0U, 1U);
        if (Key_PollPressed(0U, 220U) != 0U) return 1;
        if (Key_PollPressed(0U, 240U) != 1U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "short_and_long")) {
        Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
        Key_TestSetRaw(0U, 1U);
        Key_PollEvent(0U, 100U, 500U);
        if (Key_PollEvent(0U, 120U, 500U) != KEY_EVT_NONE) return 1;
        if (Key_PollEvent(0U, 619U, 500U) != KEY_EVT_NONE) return 1;
        if (Key_PollEvent(0U, 620U, 500U) != KEY_EVT_LONG) return 1;
        Key_TestSetRaw(0U, 0U);
        Key_PollEvent(0U, 650U, 500U);
        if (Key_PollEvent(0U, 670U, 500U) != KEY_EVT_NONE) return 1;
        Key_TestSetRaw(0U, 1U);
        Key_PollEvent(0U, 700U, 500U);
        Key_PollEvent(0U, 720U, 500U);
        Key_TestSetRaw(0U, 0U);
        Key_PollEvent(0U, 750U, 500U);
        if (Key_PollEvent(0U, 770U, 500U) != KEY_EVT_SHORT) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "repeat_hold")) {
        Key_InitChannel(1U, GPIOB, GPIO_Pin_5);
        Key_TestSetRaw(1U, 1U);
        Key_PollRepeat(1U, 100U, 500U, 100U);
        if (Key_PollRepeat(1U, 120U, 500U, 100U) != 1U) return 1;
        if (Key_PollRepeat(1U, 619U, 500U, 100U) != 0U) return 1;
        if (Key_PollRepeat(1U, 620U, 500U, 100U) != 1U) return 1;
        if (Key_PollRepeat(1U, 719U, 500U, 100U) != 0U) return 1;
        if (Key_PollRepeat(1U, 720U, 500U, 100U) != 1U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "is_down_combo")) {
        Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
        Key_InitChannel(1U, GPIOB, GPIO_Pin_5);
        Key_TestSetRaw(0U, 1U);
        Key_TestSetRaw(1U, 1U);
        Key_PollPressed(0U, 100U);
        Key_PollPressed(1U, 100U);
        if (Key_IsDown(0U) != 0U) return 1;
        if (Key_PollPressed(0U, 120U) != 1U) return 1;
        if (Key_PollPressed(1U, 120U) != 1U) return 1;
        if (Key_IsDown(0U) != 1U || Key_IsDown(1U) != 1U) return 1;
        if (Key_IsDown(5U) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "wraparound")) {
        Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
        Key_TestSetRaw(0U, 1U);
        Key_PollPressed(0U, 0xFFFFFFF0U);
        if (Key_PollPressed(0U, 0x00000004U) != 1U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["debounce_and_edge", "boot_held_guard", "short_and_long", "repeat_hold", "is_down_combo", "wraparound"])


def run_mathkit_tests() -> dict:
    mk_h = (KIT_DIR / "MathKit.h").read_text(encoding="utf-8")
    mk_c = (KIT_DIR / "MathKit.c").read_text(encoding="utf-8").replace('#include "MathKit.h"', "")
    program = mk_h + "\n" + mk_c + """
#include <math.h>
int main(int argc, char **argv)
{
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "arith_and_split")) {
        uint8_t neg = 0U;
        uint32_t ip = 0U, fp = 0U;
        if (MathKit_Clamp(15, 20, 10) != 15 || MathKit_Clamp(5, 10, 20) != 10) return 1;
        if (MathKit_AbsDiff(-100, 50) != 150U) return 1;
        if (MathKit_RoundDiv(5, 2) != 3 || MathKit_RoundDiv(-5, 2) != -3 || MathKit_RoundDiv(5, 0) != 0) return 1;
        if (MathKit_MulDivRound(100000, 30000, 100000) != 30000) return 1;
        if (MathKit_MapLinear(150, 100, 200, 0, 100) != 50) return 1;
        if (MathKit_MapLinear(150, 200, 100, 0, 100) != 50) return 1;
        MathKit_SplitFixed(-5, 10U, &neg, &ip, &fp);
        if (neg != 1U || ip != 0U || fp != 5U) return 1;
        MathKit_SplitFixed(2996, 100U, &neg, &ip, &fp);
        if (neg != 0U || ip != 29U || fp != 96U) return 1;
        if (MathKit_Gcd(48U, 18U) != 6U || MathKit_Lcm(12U, 18U) != 36U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "filters_ema_kalman")) {
        MathKitEma ema;
        MathKitKalman1D kf;
        int32_t out = 0;
        int i;
        MathKit_EmaInit(&ema, 250U);
        if (MathKit_EmaUpdate(&ema, 1000) != 1000) return 1;
        for (i = 0; i < 30; i++) out = MathKit_EmaUpdate(&ema, 2000);
        if (out < 1995 || out > 2000) return 1;

        MathKit_KalmanInit(&kf, 10U, 400U);
        if (MathKit_KalmanUpdate(&kf, 1000) != 1000) return 1;
        for (i = 0; i < 20; i++) {
            out = MathKit_KalmanUpdate(&kf, (i & 1) ? 1050 : 950);
        }
        if (out < 980 || out > 1020) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "filters_win_spike_rate")) {
        MathKitWin w;
        MathKitSpikeGuard sg;
        MathKitHyst h;
        int32_t m5[5] = {10, 999, 12, 11, 13};
        if (MathKit_Median3(30, 10, 20) != 20) return 1;
        if (MathKit_Median5(m5) != 12) return 1;

        MathKit_WinInit(&w, 5U);
        MathKit_WinPushAvg(&w, 100);
        MathKit_WinPushAvg(&w, 100);
        MathKit_WinPushAvg(&w, 100);
        MathKit_WinPushAvg(&w, 100);
        if (MathKit_WinPushAvg(&w, 9999) != 2080) return 1;
        if (MathKit_WinPushTrimAvg(&w, 100) != 100) return 1;
        if (MathKit_WinPushMedian(&w, 100) != 100) return 1;

        MathKit_SpikeInit(&sg, 50, 3U);
        if (MathKit_SpikeUpdate(&sg, 100) != 100) return 1;
        if (MathKit_SpikeUpdate(&sg, 900) != 100) return 1;
        if (MathKit_SpikeUpdate(&sg, 900) != 100) return 1;
        if (MathKit_SpikeUpdate(&sg, 900) != 900) return 1;

        MathKit_HystInit(&h, 100, 150, 0U);
        if (MathKit_HystUpdate(&h, 120) != 0U || MathKit_HystUpdate(&h, 150) != 1U || MathKit_HystUpdate(&h, 120) != 1U || MathKit_HystUpdate(&h, 100) != 0U) return 1;
        if (MathKit_RateLimit(100, 150, 10) != 110 || MathKit_RateLimit(100, 95, 10) != 95) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "isqrt_stats_rms")) {
        uint16_t buf[64];
        uint16_t mn, mx, mean, ac_rms, peak;
        int i;
        if (MathKit_Isqrt32(0xFFFFFFFFU) != 65535U) return 1;
        if (MathKit_Isqrt64(10000000000ULL) != 100000U) return 1;
        for (i = 0; i < 64; i++) {
            buf[i] = (uint16_t)(1000.0 + 500.0 * sin(2.0 * 3.1415926535 * i / 64.0));
        }
        MathKit_StatsU16(buf, 64U, &mn, &mx, &mean);
        if (mean < 995U || mean > 1005U || mx < 1490U || mn > 510U) return 1;
        if (MathKit_FindPeakIdxU16(buf, 64U, &peak) != 16U || peak != mx) return 1;
        if (MathKit_CalcRmsU16(buf, 64U) < 1050U) return 1;
        ac_rms = MathKit_CalcAcRmsU16(buf, 64U, &mean);
        if (ac_rms < 348U || ac_rms > 360U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "dft_single_tone")) {
        uint16_t buf[100];
        uint16_t m1, m2, m3;
        int i;
        for (i = 0; i < 100; i++) {
            double t = (double)i / 10000.0;
            buf[i] = (uint16_t)(1500.0 + 500.0 * sin(2.0 * 3.1415926535 * 1000.0 * t) + 150.0 * cos(2.0 * 3.1415926535 * 3000.0 * t));
        }
        m1 = MathKit_DftMagU16(buf, 100U, 1000U, 10000U);
        m3 = MathKit_DftMagU16(buf, 100U, 3000U, 10000U);
        m2 = MathKit_DftMagU16(buf, 100U, 2000U, 10000U);
        if (m1 < 490U || m1 > 510U) return 1;
        if (m3 < 140U || m3 > 160U) return 1;
        if (m2 > 10U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "pid_pos_antiwindup")) {
        MathKitPid pid;
        int32_t out = 0, meas = 0;
        int i;
        MathKit_PidInit(&pid, 1200, 3000, 50, 0, 1000);
        MathKit_PidSetDeadband(&pid, 2);
        for (i = 0; i < 150; i++) {
            out = MathKit_PidUpdate(&pid, 500, meas, 20U);
            meas += (out - meas / 2) / 5;
        }
        if (meas < 470 || meas > 530) return 1;
        MathKit_PidReset(&pid);
        if (MathKit_PidUpdate(&pid, 10000, 0, 20U) != 1000) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "pid_delta")) {
        MathKitPid pid;
        int32_t d1, d2;
        MathKit_PidInit(&pid, 1000, 200, 100, -500, 500);
        d1 = MathKit_PidUpdateDelta(&pid, 100, 0);
        d2 = MathKit_PidUpdateDelta(&pid, 100, 50);
        if (d1 != 100 || d2 >= 0) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "lut_calib_fit")) {
        const int32_t xs_asc[4] = {0, 100, 200, 300};
        const int32_t ys_asc[4] = {0, 1000, 3000, 6000};
        const int32_t ntc_adc[3] = {3000, 2000, 1000};
        const int32_t ntc_c10[3] = {100, 250, 500};
        const int32_t fx[4] = {0, 10, 20, 30};
        const int32_t fy[4] = {10, 30, 50, 70};
        int32_t k = 0, b = 0;
        if (MathKit_LutInterp(150, xs_asc, ys_asc, 4U) != 2000) return 1;
        if (MathKit_LutInterp(-50, xs_asc, ys_asc, 4U) != 0) return 1;
        if (MathKit_LutInterp(2500, ntc_adc, ntc_c10, 3U) != 175) return 1;
        if (MathKit_CalibTwoPoint(150, 100, 1000, 200, 2000) != 1500) return 1;
        if (!MathKit_LinearFit(fx, fy, 4U, 1000, &k, &b) || k != 2000 || b != 10000) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "trig_atan2_hypot")) {
        if (MathKit_SinDegQ14(0) != 0 || MathKit_SinDegQ14(30) != 8192 || MathKit_SinDegQ14(90) != 16384) return 1;
        if (MathKit_SinDegQ14(-90) != -16384 || MathKit_CosDegQ14(180) != -16384) return 1;
        if (MathKit_SinDeciDegQ14(450) < 11580 || MathKit_SinDeciDegQ14(450) > 11590) return 1;
        if (MathKit_Atan2Deg(100, 100) != 45 || MathKit_Atan2Deg(-100, 0) != -90 || MathKit_Atan2Deg(0, -100) != 180) return 1;
        if (MathKit_Hypot32(30000, 40000) != 50000U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "crc_and_bcd")) {
        const uint8_t msg[9] = {'1','2','3','4','5','6','7','8','9'};
        if (MathKit_Crc16Modbus(msg, 9U) != 0x4B37U) return 1;
        if (MathKit_BcdToBin(0x59U) != 59U || MathKit_BinToBcd(59U) != 0x59U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, [
        "arith_and_split", "filters_ema_kalman", "filters_win_spike_rate",
        "isqrt_stats_rms", "dft_single_tone", "pid_pos_antiwindup",
        "pid_delta", "lut_calib_fit", "trig_atan2_hypot", "crc_and_bcd",
    ])


def run_phase_relock_tests() -> dict:
    # Exercise the production Service + CC interrupt with a 1 ms foreground tick.
    source = (KIT_DIR / "PhaseSync.c").read_text(encoding="utf-8")
    source = source[:source.index("void PhaseSync_Init(")] + source[source.index("static uint32_t sync_timeout_ms("):]
    source = source.replace('#include "PhaseSync.h"', '').replace('#include "Tick.h"', '')
    program = r"""
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
static unsigned now, capture_us, output;
static struct {uint16_t CCMR2;} tim;
#define TIM1 (&tim)
#define TIM_CCMR2_OC4M 0x7000U
#define TIM_OCMode_PWM1 96U
#define TIM_OCMode_PWM2 112U
#define TIM_OCMode_Toggle 48U
#define __get_PRIMASK() 0U
#define __disable_irq() ((void)0)
#define __set_PRIMASK(m) ((void)(m))
#define Tick_GetMs() now
#define ENABLE 1
#define DISABLE 0
#define RESET 0
#define TIM_IT_CC1 2
#define TIM_IT_CC4 16
#define TIM_GetITStatus(t,k) ((k)==TIM_IT_CC1)
#define TIM_GetFlagStatus(t,k) 0
#define TIM_ClearITPendingBit(t,k) ((void)0)
#define TIM_SetCompare4(t,k) ((void)0)
#define TIM_ITConfig(t,k,b) ((void)0)
#define TIM_GetCapture1(t) capture_us
#define TIM_ForcedOC4Config(t,k) ((void)0)
#define TIM_CtrlPWMOutputs(t,k) (output=(k))
#define TIM_ClearFlag(t,k) ((void)0)
""" + source + r"""
static int train(unsigned ms) {
    unsigned i,j;
    capture_us=ms*1000U;
    for(i=0;i<40;i++) {
        for(j=0;j<ms;j++) { now++; PhaseSync_Service(1U); }
        TIM1_CC_IRQHandler();
        if(i>=3U && (!output || last_period_us!=capture_us)) return 0;
    }
    return 1;
}
int main(int argc,char **argv) {
    unsigned hz=(unsigned)atoi(strchr(argv[1],'_')+1);
    ready=1U;
    PhaseSync_Service(1U);
    if(argv[1][0]=='d' && !train(1U)) return 1;
    if(!train(1000U/hz)) return 1;
    now+=capture_us/500U+16U;
    PhaseSync_Service(1U);
    if(output || locked || have_edge) return 1;
    if(!train(50U)) return 1;
    PhaseSync_Service(0U);
    return output || locked;
}
"""
    return compile_cases(program, ["cold_20", "cold_25", "drop_50", "drop_40", "drop_20"])


def run_capture_phasesync_tests() -> dict:
    cap_h = (KIT_DIR / "Capture.h").read_text(encoding="utf-8")
    cap_c = (KIT_DIR / "Capture.c").read_text(encoding="utf-8").replace('#include "Capture.h"', "")
    ps_h = (KIT_DIR / "PhaseSync.h").read_text(encoding="utf-8")
    ps_c = (KIT_DIR / "PhaseSync.c").read_text(encoding="utf-8").replace('#include "PhaseSync.h"', "")
    rb_h = (KIT_DIR / "RgbLed.h").read_text(encoding="utf-8")
    rb_c = (KIT_DIR / "RgbLed.c").read_text(encoding="utf-8").replace('#include "RgbLed.h"', "")
    program = "#define HOST_TEST 1\n" + cap_h + "\n" + cap_c + "\n" + ps_h + "\n" + ps_c + "\n" + rb_h + "\n" + rb_c + """
#include <math.h>
int main(int argc, char **argv)
{
    if (argc != 2) return 2;

    if (!strcmp(argv[1], "wave4_and_duty")) {
        uint16_t buf[400];
        CaptureStats st;
        int i;
        /* 200Hz @ 20kHz => 100 samples/period */
        for (i = 0; i < 400; i++) {
            buf[i] = (uint16_t)(1800.0 + 1000.0 * sin(2.0 * 3.1415926535 * i / 100.0));
        }
        Capture_AnalyzeBuffer(buf, 400U, 20000U, &st);
        if (st.wave != WAVE_SINE || st.frequency_tenths_hz < 1980U || st.frequency_tenths_hz > 2020U) return 1;

        for (i = 0; i < 400; i++) {
            buf[i] = ((i % 100) < 25) ? 2800U : 800U;
        }
        Capture_AnalyzeBuffer(buf, 400U, 20000U, &st);
        if (st.wave != WAVE_SQUARE || st.duty_permille < 240U || st.duty_permille > 260U) return 1;

        for (i = 0; i < 400; i++) {
            int p = i % 100;
            buf[i] = (uint16_t)((p < 50) ? (800 + p * 40) : (2800 - (p - 50) * 40));
        }
        Capture_AnalyzeBuffer(buf, 400U, 20000U, &st);
        if (st.wave != WAVE_TRIANGLE) return 1;

        /* Sawtooth slow-rise fast-fall */
        for (i = 0; i < 400; i++) {
            int p = i % 100;
            buf[i] = (uint16_t)(800 + p * 20);
        }
        Capture_AnalyzeBuffer(buf, 400U, 20000U, &st);
        if (st.wave != WAVE_SAWTOOTH || st.saw_dir != 1) return 1;

        /* Sawtooth fast-rise slow-fall */
        for (i = 0; i < 400; i++) {
            int p = i % 100;
            buf[i] = (uint16_t)(2800 - p * 20);
        }
        Capture_AnalyzeBuffer(buf, 400U, 20000U, &st);
        if (st.wave != WAVE_SAWTOOTH || st.saw_dir != -1) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "ring_unwrap_and_phasesync")) {
        uint16_t ring[8] = {10U, 20U, 30U, 40U, 50U, 60U, 70U, 80U};
        uint16_t out[5];
        uint8_t sh = 0U, cnt = 0U;
        uint16_t tog[4] = {0U, 0U, 0U, 0U};
        uint8_t r = 0U, g = 0U, b = 0U;
        Capture_UnwrapRing(ring, 8U, 1U, 2U, 3U, out);
        if (out[0] != 80U || out[1] != 10U || out[2] != 20U || out[3] != 30U || out[4] != 40U) return 1;

        if (!PhaseSync_CalcSchedule(10000U, 1U, 90U, &sh, tog, &cnt)) return 1;
        if (sh != 0U || cnt != 2U || tog[0] != 2500U || tog[1] != 7500U) return 1;

        if (!PhaseSync_CalcSchedule(10000U, 2U, 0U, &sh, tog, &cnt)) return 1;
        if (sh != 1U || cnt != 3U || tog[0] != 2500U || tog[1] != 5000U || tog[2] != 7500U) return 1;

        RgbLed_CalcRainbow(0U, &r, &g, &b);
        if (r != 100U || g != 0U || b != 0U) return 1;
        RgbLed_CalcRainbow(550U, &r, &g, &b);
        if (r != 100U || g != 50U || b != 100U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["wave4_and_duty", "ring_unwrap_and_phasesync"])


def run_wavegen_tests() -> dict:
    wg_h = (ROOT / "modules" / "contest-kit" / "WaveGen.h").as_posix()
    wg_c = (ROOT / "modules" / "contest-kit" / "WaveGen.c").as_posix()
    program = f"""
#define HOST_TEST
#include <stdint.h>
#include <string.h>
#include "{wg_h}"
#include "{wg_c}"
""" + r"""

int main(int argc, char **argv) {
    uint16_t lut[WAVEGEN_LUT_LEN];
    if (argc < 2) return 2;
    if (!strcmp(argv[1], "tables")) {
        if (!WaveGen_BuildTable(WAVEGEN_SINE, 2600U, 3300U, 719U, lut, 64U)) return 1;
        if (lut[16] < 560U || lut[16] > 572U || lut[48] != 0U) return 1;
        if (!WaveGen_BuildTable(WAVEGEN_HALF_SQUARE, 3000U, 3300U, 1000U, lut, 64U)) return 1;
        if (lut[0] != lut[16] || lut[31] != lut[16] || lut[48] != 0U) return 1;
        if (!WaveGen_BuildTable(WAVEGEN_HALF_TRI, 3000U, 3300U, 1000U, lut, 64U)) return 1;
        if (lut[16] <= lut[0] || lut[8] <= lut[0] || lut[48] != 0U) return 1;
        if (WaveGen_BuildTable(99U, 3000U, 3300U, 1000U, lut, 64U) != 0U) return 1;
        return 0;
    }
    if (!strcmp(argv[1], "dds_step")) {
        uint32_t step = WaveGen_CalcPhaseStep(500U, 100000U);
        uint32_t ph = 0U;
        uint32_t i;
        if (step == 0U) return 1;
        if (!WaveGen_BuildTable(WAVEGEN_SQUARE, 3300U, 3300U, 100U, lut, 64U)) return 1;
        if (WaveGen_SampleAt(lut, 0U) != 100U) return 1;
        for (i = 0U; i < 101U; i++) ph += step;
        if (WaveGen_SampleAt(lut, ph) != 0U) return 1;
        return 0;
    }
    return 2;
}
"""
    return compile_cases(program, ["tables", "dds_step"])


if __name__ == "__main__":
    results = {
        "cmdparser": run_cmdparser_tests(),
        "pwmout": run_pwmout_tests(),
        "taskframe": run_taskframe_tests(),
        "hw_audit": run_audit_tests(),
        "extra_kit": run_extra_kit_tests(),
        "freqcap": run_freqcap_tests(),
        "oledui": run_oledui_tests(),
        "keymatrix": run_keymatrix_tests(),
        "signals": run_signal_tests(),
        "peripheral": run_peripheral_tests(),
        "uart2": run_uart2_tests(),
        "adcsimple": run_adcsimple_tests(),
        "buzzer": run_buzzer_tests(),
        "key": run_key_tests(),
        "mathkit": run_mathkit_tests(),
        "capture_phasesync": run_capture_phasesync_tests(),
        "phase_relock": run_phase_relock_tests(),
        "wavegen": run_wavegen_tests(),
    }
    print(json.dumps(results, indent=2, ensure_ascii=False))
    ok = all(case["ok"] for group in results.values() for case in group.values())
    raise SystemExit(0 if ok else 1)
