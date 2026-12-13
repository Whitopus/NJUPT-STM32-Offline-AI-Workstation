import argparse
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from c_source import active_c, function_spans, if_arms, mask_c
from file_io import decode_text
from keil_build import GENERATED_KEIL_DIRS

WS_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = WS_ROOT / "templates" / "f103c8-spl"
KIT_DIR = WS_ROOT / "modules" / "contest-kit"

ALL_KIT_MODULES = [
    "Key",
    "Buzzer",
    "Breath",
    "Ultrasonic",
    "AdcSimple",
    "Dht11",
    "Encoder",
    "Servo",
    "Motor",
    "RgbLed",
    "SoftTimer",
    "CmdParser",
    "FlashStore",
    "SysDiag",
    "PwmOut",
    "TaskFrame",
    "SerialFmt",
    "OledUi",
    "FreqCap",
    "KeyMatrix",
    "Uart2",
    "MathKit",
    "DualCap",
    "PulseGen",
    "WaveGen",
]

EXAM_KIT_PRESET = [
    "Key",
    "Buzzer",
    "RgbLed",
    "SoftTimer",
    "CmdParser",
    "SysDiag",
    "Ultrasonic",
    "PwmOut",
    "TaskFrame",
    "SerialFmt",
    "OledUi",
    "AdcSimple",
]

SKELETON_REQUIRED_MODULES = [
    "Key",
    "SoftTimer",
    "CmdParser",
    "SysDiag",
    "TaskFrame",
    "SerialFmt",
    "OledUi",
    "AdcSimple",
]

KIT_API_SECTIONS = {
    "Key": (
        "### `Key.h`（最多 6 路 IPU 按键，低有效；**推荐顺位 `PA7/PB11/PA5；PB12 与有源蜂鸣二选一`（`PB10` 归 RGB-B 勿撞脚）；每路每循环仅调一次 `Poll*`**）\n"
        "`Key_InitChannel(ch, port, pin)` | `Key_PollPressed(ch, now)` | `Key_PollEvent(ch, now, long_ms)` | `Key_PollRepeat(ch, now, hold, rep)` | `Key_IsDown(ch)`(查按住/双键组合)"
    ),
    "Buzzer": (
        "### `Buzzer.h`（有源 `PB12` 低有效 / 无源默认 `PA6 TIM3_CH1`，示波器题可用 TIM2 PA1；**禁 `PB6`**）\n"
        "`Buzzer_InitActiveLow(p,pin)` | `Init(72M)` | `Buzzer_InitPin(p,pin,72M)` | `Buzzer_SetTone(hz,duty)`(0静音) | `Buzzer_Beep(hz,ms,now)`+`Service(now)` | `ServiceDoubleBeep` | `ServicePulse` | `NoteToHz(1..7)`"
    ),
    "RgbLed": (
        "### `RgbLed.h`（**纯软PWM, 不占任何TIM；默认 `PB0/PB1/PB10, active_low=1U` 共阳低亮；禁 `PB5`**）\n"
        "`RgbLed_Init(rp, rpin, gp, gpin, bp, bpin, active_low)` | `SetColor(RGB_COLOR_*)` | `ServiceBlink` | 七色渐变：`SetDuty(r,g,b)`/`ServiceRainbow(now, 4000, &r,&g,&b)` + 主循环 `ServicePwm()`"
    ),
    "SoftTimer": (
        "### `SoftTimer.h`（`SOFT_TIMER_UP / DOWN_ONCE / DOWN_LOOP`）\n"
        "`SoftTimer_Init(&t, mode, sec, blink_ms)` | `Start/Pause/Resume/Reset(&t, now)` | `Update(&t, now)` | `GetMsInSec(&t)` | `IsBlinkVisible(&t, period_ms)`(传整周期如`1000U`) | HoldGate_Update 迟滞保持"
    ),
    "CmdParser": (
        "### `CmdParser.h`（20ms空闲断帧；**`ParseKey*` `1=成功/0=失败` 判失败`==0U`，`prefix`按题面照录，含分隔符时一并传，如`\"SET_PWM=\"`；完整裸命令用`EqualsNoCase`；只在题面允许前缀时用 StartsWithNoCase**）\n"
        "拆帧：`CmdParser_FeedByteAt(&p, b, now, line, sz)` / `CmdParser_PollIdle(&p, now, 20U, line, sz)` -> `CMD_FEED_LINE`\n"
        "解析：`Trim` | `EqualsNoCase` | `StartsWithNoCase` | `ParseKeyValNoCase/Int/Fixed/Csv` | `ParseSpaceInts(line,\"LIMIT\",vals,3)` | `ExtractAngleBody(line,\"SET=\",b,48)`+`ParseTagInt(b,\"FREQ:\",min,max,&v)` | `ParseVarCsv` | `CalcAsciiSum8/Xor8/ParseHexByte`\n"
        "HEX：`HexFrame_Init(&hp, h0, h1, len, HEX_CHECK_SUM8|XOR8|NONE, use_tail, tail)` | `HexFrame_FeedByte(&hp, b, now, 50U, pay, sz, &len)` | `HexFrame_Build` 返回长度（0 失败） | HexWindow_Feed 单头定长滑窗含头校验"
    ),
    "SerialFmt": (
        "### `SerialFmt.h`（替代 `Serial_Printf`；按题面加一次 CRLF，判入队返回值）\n"
        "`SerialFmt_Printf(fmt, ...)` | `PrintfBlocking` | `SendKeyVal(k, v)` | `SendCsvInt(vals, n)` | `SendBytesBlocking(buf, len)` | `CalcSum8/Xor8`"
    ),
    "OledUi": (
        "### `OledUi.h`（`128×64` 列宽：`8×16`≤16、`6×8`≤21、`16×32`≤8、`16×16`中文≤8；**禁混用 `OLED_ShowString`，禁二次格式化**）\n"
        "- 帧：`OledUi_Init()` | `if (OledUi_BeginFrame()) { ... OledUi_CommitFrame(); }`（`BeginFrame` 已清全屏） | 主循环 `OledUi_Service()`\n"
        "- 行与分栏：`DrawRow/RowInvert(0..3, fmt, ...)` | `DrawSmallRow/SmallRowInvert(0..7, fmt, ...)` | `DrawSplitRow(0..3, inv, L, R)`（**仅全宽 `Y=0/16/32/48`**）| `DrawSplitSmallRow(0..7, inv, L, R)`\n"
        "- 菜单滚动条：`DrawSplitBar(x, y, w, inv, L, R)`（`Y=8/24/40, w=123U`）+ `DrawScrollBar(125U, 8U, 48U, top, vis, tot)` + `CalcScrollTop(sel, tot, vis, top)`\n"
        "- 任意坐标：`DrawStr/SmallStr/BigStr(x,y,s,inv)` | `Draw*Fmt` | `Draw*Align(y,OLED_UI_ALIGN_LEFT|CENTER|RIGHT,inv,fmt,...)` | **反白图文顶栏先 `DrawRect(0,0,128,16,1)` 再 `DrawGlyphs16x16Ex(...,1U)`** | `DrawBitmap16x16/Ex` | `DrawBitmap/Ex`\n"
        "- OledUi_DrawSymbol6x8(x,y,OLED_SYM_*,inv) °±Ωμ×÷≤≥≠≈↑↓←→✓✗♪●○▲▼◀▶\n"
        "- 图形显控：`DrawPixel/Line/HLine/VLine/Rect/RoundRect/ClearRect/Circle/Arc/ProgressBar/VBar/Grid/Wave/WaveEx/WaveOverlay` | `SetContrast/DisplayOn/GlobalInvert`\n"
        "- 工具：`gen_oled_font.py` | `gen_oled_icon.py --icon shield|note|radar|tower|scope --size 24|32` | `oled_preview.py oled_layout.json --sheet oled_preview.png --strict`"
    ),
    "TaskFrame": (
        "### `TaskFrame.h`（双层状态机 + `PeriodGate`）\n"
        "`TaskFrame_Init(tasks, n, id, now)` | `SetCleanupHook(SafeStopAll)` | `Switch/SwitchNext/Current()/HandleCommandNoCase(line, now)`\n"
        "子步：`Step()` | `StepJustEntered()` | `StepElapsed(now, ms)` | `NextStep(s, now)` | 节拍：`PeriodGate_Ready(&g, now, ms)`（**严禁不同周期共用同一 `PeriodGate`**）"
    ),
    "Ultrasonic": (
        "### `Ultrasonic.h`（默认 PB13/PB14；双路 Echo 必须不同 EXTI 号；5V Echo 用 FT 或分压；异步必调 EnableExti）\n"
        "**单位与轮询铁律**：`PollAsyncMedianMm(now,&mm)` 返回**毫米 `mm`=`0.1cm`(`cm10`)**，打印 `%u.%ucm` 用 `mm/10,mm%10` **严禁再 `/10`**；自带60ms节流，**主循环每轮直调，严禁套 `PeriodGate`**\n"
        "单路：`Ultrasonic_Init/EnableExti/PollAsyncMedianMm/PollAsyncMm/ResetFilter/IsFresh/UsToMmTemp` | 双路：`InitCh(0..1,...)` + `EnableExtiCh` + `PollDualAltMm(now,60,&ch,&mm)`"
    ),
    "PwmOut": (
        "### `PwmOut.h`（仅 `TIM2/3`；占用整个定时器时基，**无 `Start()` 调 `SetPct` 即启动**）\n"
        "`PwmOut_Init(&pwm, TIM2, 1U, 72000000U)` | `SetPct/Set` | 在线切档 `SetSmooth/SetPctSmooth`（跨频切换波形实测） | `Stop(&pwm)` | `IsRunning(&pwm)`"
    ),
    "DualCap": (
        "### DualCap.h TIM2 1MHz PA0=A PA1=B\n"
        "DualCap_Init(72000000U,timeout_ms) / SetAHook(fn) / Read(&r) 双路有效返1；a_hz_x10/b_hz_x10、a_lost/b_lost、dt_us、P_x10 同频B滞后正。先 Tick_Init，超时大于最长周期，钩子在ISR，校零用 DualCap_WrapPhase。"
    ),
    "PulseGen": (
        "### PulseGen.h TIM3 PA6 DMA1_CH3\n"
        "PulseGen_Init(72000000U,tick_hz) / Burst(hz≤20k,千分比,N=1..256) 周期2..65536 ticks / OneShot(高电平1..65535 ticks) 忙拒触发，Stop()或宽0立即拉低；死区/断信号先禁重触发。"
    ),
    "WaveGen": (
        "### WaveGen.h TIM3 PA6(PWM+RC) 或 SPI DAC\n"
        "InitPwmRc(72M,3300) / InitSpiDac(cs,sck,mosi,MCP4921|TLC5615,3300) | SetParams(SINE|HALF_SQUARE|HALF_TRI|SQUARE|TRIANGLE|SAWTOOTH,hz,high_mv) | Start/Stop"
    ),
    "FreqCap": (
        "### `FreqCap.h`（`TIM1_CH1 PA8`，与 `PhaseSync` 互斥）\n"
        "`FreqCap_Init(72M)` / `FreqCap_InitEx(72000000U, 500000U)` | `Poll(now, timeout, &hz_x10, &duty_pm)` | 脉宽 `GetHighUs()/GetPeriodUs()`"
    ),
    "AdcSimple": (
        "### `AdcSimple.h`（`PA0..7, PB0..1` 0~3.3V；**与 `Capture` 互斥；此处列出的 Read* 返回 `1=成功/0=失败`，禁传 `GPIO_Pin_*` 给 `ReadRaw`**）\n"
        "`AdcSimple_ReadPinRaw(port, pin, 8U, &raw)` / `ReadPinMv` / `ReadPinMvAuto` / `ReadPinPct` / `ReadVddaMv` / `ReadChipTempC10`\n"
        "**同屏显示电压/百分比/RAW 时只采一次 `ReadPinRaw` 再派生**：`RawToMv(raw, 板上实测VDDA_mV)` | `RawToPct(raw)` | `MvToDec1/Dec2(mv)` | `ScaleDividerMv` | `MapLinear` | `AdcFilter_*` | `AdcHyst_*`"
    ),
    "Encoder": "### `Encoder.h`：`Encoder_Init(pa, pina, pb, pinb); Encoder_EnableExti();` | `d = Encoder_TakeIrqDelta(); ApplyDelta 单次 delta 为 int8_t，先检查范围或分批`",
    "Dht11": "### `Dht11.h`（阻塞 20ms+关中断 4ms）：`Dht11_Init(port, pin);` | `Dht11_Poll(now, 1000U, &temp, &humi);`（`1=成功`）",
    "FlashStore": "### `FlashStore.h`（确认时写；新工程预留末页 0x0800FC00，旧工程先核链接区）：`FlashStore_Save(magic, &cfg, sizeof(cfg));` | `FlashStore_Load(magic, &cfg, sizeof(cfg));`",
    "SysDiag": "### `SysDiag.h`：`SysDiag_ReportBoot();`（`Serial_Init` 后） | `SysDiag_HeartbeatInit();` | `SysDiag_HeartbeatService(now, 500U);`",
    "Breath": "### `Breath.h`（`TIM2_CH1 PA0`）：`Breath_Init(72000000U, 4000U)` | `Breath_Start(now)` | `Breath_Service(now)`",
    "KeyMatrix": "### `KeyMatrix.h`（4×4，推荐 `PB12..15+PA0..3` 前先查复用与实物脚序）：`SetRowPin/SetColPin` | `PollChar(now)` | 松手静音 `GetHeldKey/GetHeldChar()`",
    "Servo": "### `Servo.h`（`TIM2_CH1 PA0`）：`Servo_Init(72000000U)` | `Servo_SetAngle(0..180)` | `Servo_SetPulseUs(500..2500)` | `Servo_SetOutput(0/1)`",
    "Motor": "### `Motor.h`（`TIM3_CH1 PA6`，与 `Capture` 互斥）：`Motor_Init(72000000U, p1, pin1, p2, pin2)` | `Motor_SetSpeed(-100..100)` | `Motor_Brake/Coast()`",
    "Uart2": "### `Uart2.h`（`USART2 PA2/PA3`）：`Uart2_Init(baud)` | `SetBaudRate` | `SendBytes/SendString/Printf` | `GetRxByte(&b)` | `RxAvailable()` | `FlushTx(50U)`",
    "MathKit": (
        "### `MathKit.h`（纯整数 0 浮点算法库；查原型跑 `kit_card.py math`）\n"
        "算术：`Clamp/AbsDiff/MulDivRound/MapLinear/SplitFixed/Isqrt32/64` | 滤波：`Ema_*/Kalman_*/Win_*/Spike_*/Hyst_*/RateLimit/Median3/5`\n"
        "信号：`PidInit/Update/UpdateDelta` | `StatsU16/CalcRmsU16/CalcAcRmsU16/DftMagU16` | `LutInterp/CalibTwoPoint/LinearFit` | `Sin/CosDegQ14/Atan2Deg/Hypot32/Crc16Modbus`"
    ),
}

PROJECT_GUIDE_TEXT = r"""# STM32 离线工程约定

工程根目录执行 `py -X utf8`，工具路径 `../../tools/...`。PLAN 读 `cards/PLAN.md`，DO 读 `cards/DO.md`，FIX/REWIRE 读 `cards/FIX.md`。每轮只加载当前卡、题面与所需契约；PLAN 只读 `KIT_API.md` 禁查 `kit_card --full`；确认后 1 步落 `ARCH` 即停，禁加载 `DO.md`。禁读 verify_step.py 与 ../../tools/*.py 源码，禁调 Python 沙盒。跑 verify_step.py 禁加 tail。全绿即停，勿改 ARCH.md。

- 优先交付能演示的评分闭环，再补综合档。共用硬件、常驻任务、验收点写进 ARCH。
- 禁 PA13..15/PB2(BOOT1)/PB3..7/PC13(仅心跳)/PC14..15(晶振)/TIM4。OLED PB8/PB9。F103C8 无片内 DAC/TIM5..8/ADC3，遇 DAC 题须在 PLAN 声明并用 WaveGen(PWM+RC/SPI DAC)；ADC2 无独立 DMA，双采直流用 `Capture_ReadDcPinMv`。
- 一轮只采一次按键事件；换页保留常驻业务。运行主循环禁 `Delay_ms()`。同一轮相关状态用同一 Tick。
- C89 声明放块首，源文件留末尾 LF。OLED 统一用 OledUi，禁混用 `OLED_ShowString`。串口用 `SerialFmt_Printf`，`%f` 改定点。
- 所有回复、表格与 ARCH 必须用简体中文（代码/命令/单位原样），禁译题面中文。
- 单色屏参考线/弧用虚线(dotted=1)，实时目标用实线；题定刻度数字必标，动态中文全集（色名/波形/状态）须在 PLAN 列清并规划字模，禁混无关字段。
- 每项按键交互列清引脚与生效页；串口独占任务收到启动命令前，切页键严禁切入或触发；同信号进 ADC 与数字沿脚须明示一分二接线并提示门限相位偏差。
- 用 RgbLed 软 PWM 时须节流 OLED 重绘（≥150ms 或脏变化）防频闪。
- 紧约束早停：超宽/冲突禁穷举超2次，直接换槽/分时/入歧义；列宽交 oled_preview --strict，禁开沙盒手算，出图后禁自调读图。
"""

CARD_PLAN_MD = r"""# PLAN · 全题规划与确认

1. 将完整题面原样存入 `TASK_SPEC.md`。读 `ARCH.md`、`KIT_API.md`，一次规划全卷，按得分先后列最小闭环和依赖。此阶段只写题面、设计、预览及自动字模，确认后把硬表落到 ARCH（新增≤80行）。工具终端跑，禁调Python沙盒。
2. 写 `oled_layout.json` 前逐字列齐本页必显项（数值/单位/差值/刻度/柱条/计时），缺项禁出图。严禁自加题面未要求的反白标题栏/英文副标题，省16px。
   y 按8px网格切带 0/8/16/24/32/40/48/56；屏宽128，汉字16px、8×16宽8px、6×8宽6px。超4行优先6×8，禁硬塞8×16。两行中文数据(x0..87)+必显计时00分00秒+底部柱条，直接右上拆成00分(x96,y0)、00秒(x96,y16)，释放底行。
   滑动文字独占8px整行，同高度禁放固定计时。预览最宽状态（-10.0cm、99分59秒）。英数降6×8，中文守16×16（超宽拆两行/分页，禁降12px糊字），禁反复验算与双方案，交唯一 `--strict` 全绿解。
   `py -X utf8 ../../tools/oled_preview.py --help` 查字段；用 `--list-presets` /`--preset <名>` 取排版骨架。全页用 `py -X utf8 ../../tools/oled_preview.py oled_layout.json --sheet oled_preview.png --strict --emit-font User/PlanFonts.h`。中文用 zh16，把输出的段名/COUNT 记进 ARCH；DO 用 PlanFonts.h。核字样、同屏与最坏列宽；图标留给 DO。
3. 一次交《验收表》《最坏列宽》《歧义》《接线》。逐字抠题 6 核对：
   ①常驻/跨页：每页列常驻项，确认换页仍运行。
   ②时基联动与重按：列首按、重按、到零、跨页；联动用同一时基，测试非整秒收命令。
   ③实显：核指定中英字样、单位、小数、轴端点、周期数；单色屏替代须获确认。
   ④协议：命令原样，裸命令无`=`；核定长、前导零、坏帧不改状态。
   ⑤启停与边界：核串口独占启动、端点连按和反向一步，联动输出用仪器核误差。
   ⑥数值与接线：锁定题定频表、校准值、容差。正赛 RGB 共阳 COM=3.3V，低电平亮，`active_low=1U`，三色各串限流电阻。核 `PB8=SCL/PB9=SDA`、`Capture=PA4`、`PhaseSync PA8入/PA11出`，检查实物极性、供电、仪器电平及资源冲突。
4. 一次问齐会改变实现/安全的问题，明文直接落表。算表跑 `py -X utf8 ../../tools/math_calc.py`；散件用 `../../tools/workstation.py lookup`，芯片用 `../../tools/pdf_lookup.py search <英文词>`。
"""

CARD_DO_MD = r"""# DO · 单任务实现与验证

1. 读 `TASK_SPEC.md`、`ARCH.md`、`User/main.c` 和所需 API。当前工程用 `py -X utf8 ../../tools/kit_card.py <模块>` 查原型，默认不加 `--full`，仅单个模块有疑点才加。严禁翻读 System/*.c / Hardware/*.c。优先在 `User/main.c` 写逻辑，非必要不新建 `.c`，避免改 Project.uvprojx。算法 `kit_card.py math`，示波 `kit_card.py cap sync`。图标 `gen_oled_icon.py`，中文先用 `PlanFonts.h`，仅临时缺字用 `gen_oled_font.py --append` 加到独立文件；计算 `math_calc.py`，查芯片 `pdf_lookup.py search <英文词>`。
2. 只改本任务及必要共用调度。edit_file 用短唯一锚点小步局部编辑；勿用 write_file 重写已有任务。每个按键通道/外设补齐 *_Init*（如 Key_InitChannel），切页/重绘同步更新 last_sec 等显示缓存，防每圈空刷。清理骨架演示的 T1/T2/PING 和非题面上电回包。首按/切页/SafeStopAll 分清，常驻任务主循环持续跑。端点继续同向保持，反向再离开端点；有离散档位按题面顺序。串口独占启动时，开机和其他命令不得提前启动。
3. 核状态/单位：按键一次只 Poll 一次；`SoftTimer` 闪烁传整周期；命令按题面选分隔符，坏帧不提交；仅协议允许时按空闲断帧，输出 CRLF 只加一次；ADC/捕获先判有效，换速丢旧帧；mV 转 V 整部除1000，mm 转 cm 整部除10。绘图先 `BeginFrame`，成功才清重绘标记，绘全页再 Commit，每圈 Service。
4. 跑 `py -X utf8 verify_step.py`，禁加 tail。禁读 verify_step.py 与 ../../tools/*.py 源码，禁调 Python 沙盒。全绿即停勿改 ARCH.md。严禁手动创建或编辑 `WIRING.md`。KEIL 0错0警，HW_AUDIT exit=0 与 WIRING 仅表示规则未阻断；独立核命令、可见输出和评分边界。一次失败按首个证据修，缺板测列待验。
"""

CARD_FIX_MD = r"""# FIX / REWIRE · 复现与最小修复

1. 记录输入、当前状态、实测/预期。读 `TASK_SPEC.md`、`ARCH.md`、相关 `User/main.c` 与 `WIRING.md`。System/*.c 与 Hardware/*.c 已实测冻结，本阶段按“99% 的 Bug 在 User/main.c”定位，严禁翻读 System/*.c / Hardware/*.c。用 `kit_card.py <模块>` 查 API，芯片查 `../../tools/pdf_lookup.py search <英文词>`。
2. 先区分编译、接线、状态机和刷新。查返回枚举、触发范围、节拍源与 `need_draw`。修最小根因并留原反例；硬件条件缺失就标待确认。
3. REWIRE 先比对新旧电源/地/电平与 GPIO、TIM、ADC、DMA、EXTI。改 `ARCH.md` 和引脚定义，再跑 `py -X utf8 verify_step.py`。照新生成的 `WIRING.md` 给出接线差异，交用户换线和实测。
"""

CARD_UART_TEST_MD = r"""# 纯被动可选卡：CH340 真板串口协议压测 (`UART_TEST`)

> **仅当用户本人显式要求时激活；默认只读压测，严禁修改 `User/main.c`！**

1. **防串口占用**：先确认用户已在 `SerialWeb串口调试.html` 点击「断开/关闭串口」且已烧录最新固件。
2. **禁手写脚本**：只能跑 `py -X utf8 ../../tools/uart_probe.py --list` 查 CH340 端口；若报 `[BUSY]` 立即停手提示用户断开 `SerialWeb串口调试.html`。
3. **按 `ARCH.md` 逐条压测**：测齐正常指令、边界值与非法指令（`uart_probe.py --port <COMx> --send ...`），输出《真板串口实测表》（指令/预期/实测/结论）。
4. **声明能力边界**：末尾必须注明「本测试仅验证串口收发与协议解析；OLED 画面、RGB 颜色、蜂鸣器声音与示波器波形须由用户目视/仪器确认」。测出 Bug 只报方案，等用户拍板后再改。
"""

BIONIC_ROUTER_SKILL_MD = r"""---
name: stm32-contest-router
display-name: STM32 Contest Router
description: STM32F103C8T6 离线考场路由，按当前口令加载一张阶段卡。
---

阶段卡在工程根目录 ./cards/，不在 .agents/ 下。先读 `PROJECT_GUIDE.md`，然后按请求选卡：
- PLAN 或读题/规划 → `cards/PLAN.md`
- DO 或指定任务实现 → `cards/DO.md`
- FIX / REWIRE 或故障换脚 → `cards/FIX.md`

工具按需用 `py -X utf8 ../../tools/...`。图标 `gen_oled_icon.py`，字模 `gen_oled_font.py`，计算 `math_calc.py`，原型 `kit_card.py math` / `kit_card.py cap sync`，芯片 `pdf_lookup.py`。会话交接记入 ARCH，避免重复读全卷或重复验证同一产物。
"""

OLED_LAYOUT_SAMPLE_JSON = r"""{
  "pages": [
    {
      "name": "P0_STATUS",
      "items": [
        {"type": "zh16", "x": 16, "y": 0, "text": "南邮电赛模拟"},
        {"type": "big_str_align", "align": "center", "y": 16, "text": "T=45s"},
        {"type": "small_row", "row": 7, "text": "READY PRESS START"}
      ]
    }
  ]
}
"""

PROMPTS_TXT = r"""工程路由位于 .agents/skills/stm32-contest-router/SKILL.md。
在 Bionic 项目中选择工程根目录；如未加载 Skill，直接让模型读 PROJECT_GUIDE.md 与对应阶段卡。

PLAN：粘贴完整题面（附图用括号标注口述）
确认：逐项确认歧义；未确认的硬件留待确认
DO：只实现任务 X
FIX：描述输入、当前状态、实测与预期
REWIRE：描述原脚、新脚及原因

verify_step.py 生成 WIRING.md 并报告构建和检查范围。真板验收由用户操作。
"""

ARCH_TEMPLATE = r"""# 架构与实物硬件约定

- 固定核心：F103C8T6 72MHz；OLED PB8=SCL/PB9=SDA 128×64；USART1 PA9/PA10 默认 115200。
- 外设：TIM1 给 PhaseSync 或 FreqCap；TIM2 给 DualCap/PWM/呼吸/舵机/PA1 蜂鸣之一；TIM3 给 PulseGen(DMA1_CH3)/WaveGen(PA6 PWM+RC 或 SPI DAC)/Capture/电机/PA6 蜂鸣之一。Capture 独占 ADC1/DMA1_CH1（ADC2 无独立 DMA，双采直流用 `Capture_ReadDcPinMv`）。F103C8 无片内 DAC/TIM5..8/ADC3。禁 PA13/14/15、PB2(BOOT1)、PB3..7、PC13(仅心跳)/PC14/15(晶振)、TIM4。
- 推荐散件：按键 PA7/PB11/PA5；PB12 接有源蜂鸣或作备用按键。正赛 RGB 共阳 PB0/PB1/PB10，COM接3.3V，低电平亮，active_low=1U，三色各串限流电阻；超声波 PB13/PB14，Echo 电平待核。

## 确认后的题面、资源与验收

| 评分项 | 状态/事件与输出 | 独占/共享资源 | 待确认或演示点 |
|---|---|---|---|
| 待填写 | | | |

## OLED 排版

| 页面 | Y 像素带 | 控件/API | 最坏文本（列数/容量） |
|---|---|---|---|
| 待填写 | | | |
"""

SKELETON_MAIN_C = r"""#include "stm32f10x.h"
#include "Tick.h"
#include "Delay.h"
#include "Serial.h"
#include "OLED.h"
#include "OLED_GFX.h"
#include "Key.h"
#include "SoftTimer.h"
#include "CmdParser.h"
#include "SysDiag.h"
#include "TaskFrame.h"
#include "SerialFmt.h"
#include "OledUi.h"
#include <string.h>

static SoftTimer g_sys_timer;
static CmdParser g_cmd;
static PeriodGate g_draw_gate;
static uint8_t g_paint = 1U;

static void SafeStopAll(void)
{
    /* 切任务全局兜底清理：此处统一关停蜂鸣器/RGB/PWM等 */
}

static void Task1_Enter(uint32_t now) { (void)now; g_paint = 1U; }
static void Task1_Service(uint32_t now)
{
    /* 示例：任务内非阻塞多步状态机（严禁调用 Delay_ms） */
    switch (TaskFrame_Step())
    {
    case 0U:
        if (TaskFrame_StepJustEntered()) { /* 入步动作 */ }
        if (TaskFrame_StepElapsed(now, 1000U)) TaskFrame_NextStep(1U, now);
        break;
    default:
        if (TaskFrame_StepJustEntered()) { /* 下一步动作 */ }
        if (TaskFrame_StepElapsed(now, 1000U)) TaskFrame_NextStep(0U, now);
        break;
    }
}
static void Task1_Exit(uint32_t now) { (void)now; }

static void Task2_Enter(uint32_t now) { (void)now; g_paint = 1U; }
static void Task2_Service(uint32_t now) { (void)now; }
static void Task2_Exit(uint32_t now) { (void)now; }

static const TaskDef g_tasks[] = {
    {"T1", Task1_Enter, Task1_Service, Task1_Exit},
    {"T2", Task2_Enter, Task2_Service, Task2_Exit},
};

static void HandleLine(const char *line, uint32_t now)
{
    if (TaskFrame_HandleCommand(line, now))
    {
        SerialFmt_Printf("OK %s\r\n", line);
        return;
    }
    if (strcmp(line, "PING") == 0)
    {
        Serial_SendString("PONG\r\n");
    }
    else
    {
        Serial_SendString("ERR CMD\r\n");
    }
}

static void Draw(uint32_t now, uint32_t sec)
{
    if (!g_paint && !PeriodGate_Ready(&g_draw_gate, now, 200U)) return;
    if (!OledUi_BeginFrame()) return;
    g_paint = 0U;

    OledUi_DrawRowInvert(0U, "TASK:%u  T:%03lus", (unsigned int)(TaskFrame_Current() + 1U), (unsigned long)sec);
    OledUi_DrawRow(1U, "READY");
    OledUi_DrawRow(2U, "");
    OledUi_DrawRow(3U, "");
    OledUi_CommitFrame();
}

int main(void)
{
    uint32_t now;
    uint32_t sec;
    uint8_t rx_byte;
    uint8_t rx_budget;
    char line[48];

    SystemCoreClockUpdate();
    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);
    Tick_Init();
    Delay_Init();
    Delay_ms(100U);
    Serial_Init();
    SysDiag_ReportBoot();
    SysDiag_HeartbeatInit();

    OledUi_Init();
    Key_InitChannel(0U, GPIOA, GPIO_Pin_7);
    CmdParser_Init(&g_cmd);
    SoftTimer_Init(&g_sys_timer, SOFT_TIMER_UP, 0U, 0U);
    now = Tick_GetMs();
    SoftTimer_Start(&g_sys_timer, now);
    PeriodGate_Reset(&g_draw_gate, now);
    TaskFrame_SetCleanupHook(SafeStopAll);
    TaskFrame_Init(g_tasks, (uint8_t)(sizeof(g_tasks) / sizeof(g_tasks[0])), 0U, now);

    Serial_SendString("STM32 READY\r\n");

    for (;;)
    {
        now = Tick_GetMs();
        SysDiag_HeartbeatService(now, 500U);

        rx_budget = 32U;
        while (rx_budget != 0U && Serial_GetRxByte(&rx_byte) != 0U)
        {
            rx_budget--;
            if (CmdParser_FeedByteAt(&g_cmd, rx_byte, now, line, (uint8_t)sizeof(line)) == CMD_FEED_LINE)
            {
                HandleLine(line, now);
            }
        }
        if (rx_budget != 0U && CmdParser_PollIdle(&g_cmd, now, 20U, line, (uint8_t)sizeof(line)) == CMD_FEED_LINE)
        {
            HandleLine(line, now);
        }

        if (Key_PollPressed(0U, now))
        {
            TaskFrame_SwitchNext(now);
        }

        sec = SoftTimer_Update(&g_sys_timer, now);
        TaskFrame_Service(now);
        Draw(now, sec);
        OledUi_Service();
    }
}
"""

VERIFY_STEP_TEMPLATE = '''import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJ_DIR = Path(__file__).resolve().parent
WS_ROOT = PROJ_DIR.parents[1]
VDIR = WS_ROOT / "validation" / "contest-sbq" / "__NAME__"
LEDGER = VDIR / "verify-ledger.jsonl"


def main():
    keil_cmd = [sys.executable, "-X", "utf8", str(WS_ROOT / "tools" / "keil_build.py"), str(PROJ_DIR / "Project.uvprojx")]
    kr = subprocess.run(keil_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        keil_data = json.loads(kr.stdout)
    except (json.JSONDecodeError, TypeError):
        keil_data = {"ok": False, "failure": kr.stderr.strip() or kr.stdout.strip() or "Keil 工具没有返回 JSON"}
    if not isinstance(keil_data, dict):
        keil_data = {"ok": False, "failure": "Keil 工具返回的 JSON 不是对象"}
    if kr.returncode != 0:
        keil_data["ok"] = False
        keil_data.setdefault("failure", f"Keil 工具退出码 {kr.returncode}")

    hw_cmd = [sys.executable, "-X", "utf8", str(WS_ROOT / "tools" / "stm32_hw_audit.py"), str(PROJ_DIR)]
    hwr = subprocess.run(hw_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    hw_out = (hwr.stdout + "\\n" + hwr.stderr).strip().splitlines()

    wiring_md = PROJ_DIR / "WIRING.md"
    wg_cmd = [sys.executable, "-X", "utf8", str(WS_ROOT / "tools" / "wiring_guide.py"), str(PROJ_DIR), "--out", str(wiring_md)]
    wgr = subprocess.run(wg_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")

    host_test = VDIR / "host_behavior_test.py"
    has_host_test = host_test.exists()
    host_exit = None
    host_out = ["HOST_BEHAVIOR: skipped (考场无宿主测试，请以上板实测为准)"]
    if has_host_test:
        hr = subprocess.run([sys.executable, "-X", "utf8", str(host_test)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        host_exit = hr.returncode
        host_out = (hr.stdout + "\\n" + hr.stderr).strip().splitlines()

    VDIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "keil_ok": bool(keil_data.get("ok")),
        "keil_errors": keil_data.get("errors"),
        "keil_warnings": keil_data.get("warnings"),
        "keil_run": keil_data.get("run"),
        "keil_driver_exit": kr.returncode,
        "keil_failure": keil_data.get("failure"),
        "hw_audit_exit": hwr.returncode,
        "hw_audit_out": hw_out,
        "wiring_exit": wgr.returncode,
        "host_exit": host_exit,
        "host_out": host_out,
    }
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\\n")

    print(f"KEIL: ok={entry['keil_ok']} errors={entry['keil_errors']} warnings={entry['keil_warnings']} run={entry['keil_run']}")
    if entry["keil_failure"]:
        print("  " + entry["keil_failure"])
    if (not entry["keil_ok"] or (entry["keil_warnings"] or 0) > 0) and keil_data.get("log"):
        try:
            log_lines = Path(keil_data["log"]).read_text(encoding="utf-8-sig", errors="replace").splitlines()
            for line in log_lines:
                if "error:" in line.lower() or "warning:" in line.lower():
                    print("  " + line)
        except OSError as error:
            print(f"  无法读取 Keil 日志：{error}")
    print(f"HW_AUDIT: exit={hwr.returncode}")
    for l in hw_out[:20]:
        print("  " + l)
    print(f"WIRING: exit={wgr.returncode} file=WIRING.md")
    if wgr.returncode != 0:
        for l in (wgr.stdout + "\\n" + wgr.stderr).strip().splitlines()[:12]:
            print("  " + l)
    print(f"HOST_BEHAVIOR: exit={host_exit}")
    for l in host_out[:15]:
        print("  " + l)
    ok_all = (entry["keil_ok"] and entry["keil_errors"] == 0 and entry["keil_warnings"] == 0
              and hwr.returncode == 0 and wgr.returncode == 0 and (not has_host_test or host_exit == 0))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
'''


def resolve_kit_modules(kit_arg: str) -> list[str]:
    lookup = {m.lower(): m for m in ALL_KIT_MODULES}
    selected = []
    for raw in kit_arg.split(","):
        key = raw.strip().lower()
        if not key:
            continue
        if key == "exam":
            for mod in EXAM_KIT_PRESET:
                if mod not in selected:
                    selected.append(mod)
            continue
        if key not in lookup:
            raise ValueError(f"未知积木模块: {raw.strip()}，可选: exam, {', '.join(ALL_KIT_MODULES)}")
        mod = lookup[key]
        if mod not in selected:
            selected.append(mod)
    return selected


def _strip_c_comments(src: str) -> str:
    return active_c(src)


def _find_c_func_body_span(src: str, func_name: str) -> tuple[int, int] | None:
    spans = function_spans(mask_c(active_c(src), literals=True), func_name, "void")
    return spans[0] if len(spans) == 1 else None


def _merge_irq_transfers(src: str, transfers: dict[str, list[tuple[str, str]]]) -> str:
    """Add each forwarder once in a visible handler, or reject ambiguous variants."""
    includes = {header for forwarders in transfers.values() for header, _ in forwarders}
    for header in sorted(includes):
        pattern = rf'(?m)^[ \t]*#[ \t]*include[ \t]*"{re.escape(header)}"[ \t]*$'
        if not re.search(pattern, active_c(src, definite=True)):
            src = f'#include "{header}"\n' + src

    for vector, forwarders in transfers.items():
        possible = mask_c(active_c(src), literals=True)
        definite = mask_c(active_c(src, definite=True), literals=True)
        spans = function_spans(possible, vector, "void")
        definite_spans = function_spans(definite, vector, "void")
        if spans != definite_spans or len(spans) > 1:
            raise RuntimeError(f"stm32f10x_it.c {vector} 存在重复或条件不明的定义")
        if not spans:
            body = "\n".join(f"    {fn}();" for _, fn in forwarders)
            src = src.rstrip() + f"\n\nvoid {vector}(void)\n{{\n{body}\n}}\n"
            continue

        start, end = spans[0]
        body = definite[start:end]
        guarded = if_arms(body)
        missing = []
        for _, fn in forwarders:
            pattern = rf"\b{re.escape(fn)}\s*\(\s*\)\s*;"
            present = list(re.finditer(pattern, possible[start:end]))
            confirmed = list(re.finditer(pattern, body))
            if ([call.start() for call in present] != [call.start() for call in confirmed] or len(present) > 1
                    or re.search(rf"\bif\s*\([^;{{}}]*\)\s*{pattern}", body)
                    or any(lo < call.start() < hi for call in confirmed for lo, hi, _, _ in guarded)):
                raise RuntimeError(f"stm32f10x_it.c {vector} 的 {fn} 调用重复或处于条件分支")
            if not present:
                missing.append(f"    {fn}();")
        if missing:
            if re.search(r"\breturn\b", body):
                raise RuntimeError(f"stm32f10x_it.c {vector} 可提前返回，请在返回前接好中断转发")
            # Append after existing statements so C89 local declarations stay at block entry.
            src = src[:end].rstrip(" \t") + "\n" + "\n".join(missing) + "\n" + src[end:]
    return src


def patch_new_project_base(proj_dir: Path) -> None:
    sys_dir = proj_dir / "System"
    for mod in ("Capture", "PhaseSync"):
        for ext in (".h", ".c"):
            src_file = KIT_DIR / f"{mod}{ext}"
            if src_file.exists():
                shutil.copy2(src_file, sys_dir / src_file.name)

    hw_dir = proj_dir / "Hardware"
    gfx_h = hw_dir / "OLED_GFX.h"
    if gfx_h.exists():
        gh_txt = decode_text(gfx_h.read_bytes()).replace("\r\n", "\n")
        if not re.search(r"\bvoid\s+OLED_GFX_ForceFullRefresh\s*\(", active_c(gh_txt)):
            gh_txt = gh_txt.replace(
                "void OLED_GFX_SendPage(uint8_t Page);",
                "void OLED_GFX_SendPage(uint8_t Page);\nvoid OLED_GFX_ForceFullRefresh(void);",
            )
            if not re.search(r"\bvoid\s+OLED_GFX_ForceFullRefresh\s*\(", active_c(gh_txt)):
                raise RuntimeError("OLED_GFX.h 缺少全刷声明和补丁锚点")
            gfx_h.write_text(gh_txt, encoding="utf-8")

    gfx_c = hw_dir / "OLED_GFX.c"
    if gfx_c.exists():
        gc_txt = decode_text(gfx_c.read_bytes()).replace("\r\n", "\n")
        if not re.search(r"\bstatic\s+uint8_t\s+OLED_GFX_SentValid\b", active_c(gc_txt)):
            gc_txt = gc_txt.replace(
                "#include \"Config.h\"",
                "#include \"Config.h\"\n#include <string.h>",
            )
            gc_txt = gc_txt.replace(
                "static uint8_t OLED_GFX_Buffer[8][128];",
                "static uint8_t OLED_GFX_Buffer[8][128];\nstatic uint8_t OLED_GFX_Sent[8][128];\nstatic uint8_t OLED_GFX_SentValid = 0U;\nstatic uint8_t OLED_GFX_SkipCnt[8];",
            )
            gc_txt = gc_txt.replace(
                "void OLED_GFX_Init(void)\n{\n\tOLED_GFX_Clear();",
                "void OLED_GFX_Init(void)\n{\n\tOLED_GFX_SentValid = 0U;\n\tmemset(OLED_GFX_SkipCnt, 0, sizeof(OLED_GFX_SkipCnt));\n\tOLED_GFX_Clear();",
            )
            gc_txt = gc_txt.replace(
                "\tif (Page >= 8)\n\t{\n\t\treturn;\n\t}",
                "\tif (Page >= 8)\n\t{\n\t\treturn;\n\t}\n\tif ((OLED_GFX_SentValid & (1U << Page)) != 0U && OLED_GFX_SkipCnt[Page] < 24U && memcmp(OLED_GFX_Buffer[Page], OLED_GFX_Sent[Page], 128U) == 0)\n\t{\n\t\tOLED_GFX_SkipCnt[Page]++;\n\t\treturn;\n\t}",
            )
            gc_txt = gc_txt.replace(
                "\tfor (i = 0; i < 128; i ++)\n\t{\n\t\tOLED_GFX_SendByte(OLED_GFX_Buffer[Page][i]);\n\t}\n\tOLED_GFX_I2C_Stop();\n}",
                "\tfor (i = 0; i < 128; i ++)\n\t{\n\t\tOLED_GFX_SendByte(OLED_GFX_Buffer[Page][i]);\n\t}\n\tOLED_GFX_I2C_Stop();\n\tmemcpy(OLED_GFX_Sent[Page], OLED_GFX_Buffer[Page], 128U);\n\tOLED_GFX_SkipCnt[Page] = 0U;\n\tOLED_GFX_SentValid |= (uint8_t)(1U << Page);\n}\n\nvoid OLED_GFX_ForceFullRefresh(void)\n{\n\tOLED_GFX_SentValid = 0U;\n\tmemset(OLED_GFX_SkipCnt, 0, sizeof(OLED_GFX_SkipCnt));\n}",
                1,
            )
        gfx_active = mask_c(active_c(gc_txt), literals=True)
        refresh_spans = function_spans(gfx_active, "OLED_GFX_ForceFullRefresh", "void")
        page_spans = function_spans(gfx_active, "OLED_GFX_SendPage", "void")
        if (len(refresh_spans) != 1 or len(page_spans) != 1
                or not re.search(r"OLED_GFX_SkipCnt\s*\[\s*Page\s*\]\s*<\s*24U\b", gfx_active[slice(*page_spans[0])])
                or not re.search(r"OLED_GFX_SkipCnt\s*\[\s*Page\s*\]\s*=\s*0U\b", gfx_active[slice(*page_spans[0])])):
            raise RuntimeError("OLED_GFX.c 全刷热修补丁锚点未完整命中")
        if re.search(r"\bOLED_GFX_DrawLine\b", gfx_active):
            dl_span = _find_c_func_body_span(gc_txt, "OLED_GFX_DrawLine")
            if dl_span is None:
                raise RuntimeError("OLED_GFX.c 未找到 OLED_GFX_DrawLine 函数体")
            dl_body = gc_txt[dl_span[0] : dl_span[1]]
            decls = re.finditer(
                r"\bint16_t\b(?=\s+[^;{}]*\b(?:Dx|Dy|Error|DoubleError)\b[^;{}]*;)",
                mask_c(active_c(dl_body), literals=True),
            )
            dl_body_new = dl_body
            for decl in reversed(list(decls)):
                dl_body_new = dl_body_new[:decl.start()] + "int32_t" + dl_body_new[decl.end():]
            dl_body_new = re.sub(
                r"Dx\s*=\s*\(\s*X1\s*>=\s*X0\s*\)\s*\?\s*X1\s*-\s*X0\s*:\s*X0\s*-\s*X1\s*;",
                "Dx = (X1 >= X0) ? ((int32_t)X1 - (int32_t)X0) : ((int32_t)X0 - (int32_t)X1);",
                dl_body_new,
            )
            dl_body_new = re.sub(
                r"Dy\s*=\s*\(\s*Y1\s*>=\s*Y0\s*\)\s*\?\s*Y1\s*-\s*Y0\s*:\s*Y0\s*-\s*Y1\s*;",
                "Dy = (Y1 >= Y0) ? ((int32_t)Y1 - (int32_t)Y0) : ((int32_t)Y0 - (int32_t)Y1);",
                dl_body_new,
            )
            dl_chk = mask_c(active_c(dl_body_new, definite=True), literals=True)
            if re.search(r"\bint16_t\b[^;]*\b(?:Dx|Dy|Error|DoubleError)\b", dl_chk):
                raise RuntimeError("OLED_GFX.c DrawLine 仍存在 int16_t 窄变量")
            for var_name in ("Dx", "Dy", "Error", "DoubleError"):
                if not re.search(rf"\bint32_t\s+(?:[A-Za-z_]\w*\s*,\s*)*{var_name}\s*(?:,|;|=)", dl_chk):
                    raise RuntimeError(f"OLED_GFX.c DrawLine 加宽校验失败: 缺少 int32_t {var_name}")
            gc_txt = gc_txt[: dl_span[0]] + dl_body_new + gc_txt[dl_span[1] :]
        gfx_c.write_text(gc_txt, encoding="utf-8")

    ser_h = sys_dir / "Serial.h"
    if ser_h.exists():
        sh_txt = decode_text(ser_h.read_bytes()).replace("\r\n", "\n")
        if not re.search(r"\buint8_t\s+Serial_SendBytes\s*\(", active_c(sh_txt)):
            sh_txt = sh_txt.replace(
                "void Serial_TXHandler(void);",
                "uint8_t Serial_SendBytes(const uint8_t *Data, uint16_t Length);\n"
                "uint8_t Serial_IsTxBusy(void);\n"
                "void Serial_FlushTx(uint32_t TimeoutMs);\n"
                "void Serial_SetBaudRate(uint32_t BaudRate);\n"
                "uint16_t Serial_RxAvailable(void);\n"
                "void Serial_TXHandler(void);",
            )
            if not re.search(r"\buint8_t\s+Serial_SendBytes\s*\(", active_c(sh_txt)):
                raise RuntimeError("Serial.h 缺少 SendBytes 声明和补丁锚点")
            ser_h.write_text(sh_txt, encoding="utf-8")

    ser_c = sys_dir / "Serial.c"
    if ser_c.exists():
        sc_txt = decode_text(ser_c.read_bytes()).replace("\r\n", "\n")
        if not function_spans(mask_c(active_c(sc_txt), literals=True), "Serial_SendBytes", "uint8_t"):
            sc_txt = sc_txt.replace("#define SERIAL_RX_SIZE 64", "#define SERIAL_RX_SIZE 256")
            sc_txt = sc_txt.replace("GPIO_Mode_IN_FLOATING;", "GPIO_Mode_IPU;")
            sc_txt = sc_txt.replace(
                "NVIC_InitStructure.NVIC_IRQChannelPreemptionPriority = 3;",
                "NVIC_InitStructure.NVIC_IRQChannelPreemptionPriority = 1;",
            )
            sc_txt = sc_txt.rstrip() + (
                "\n\nuint8_t Serial_SendBytes(const uint8_t *Data, uint16_t Length)\n{\n"
                "\tif (Data == 0)\n\t{\n\t\tSerial_DropCount ++;\n\t\treturn 0;\n\t}\n"
                "\tif (Length == 0U) return 1;\n"
                "\tif (Length > Serial_GetTxFreeBytes())\n\t{\n\t\tSerial_DropCount ++;\n\t\treturn 0;\n\t}\n"
                "\tSerial_TxPut((const char *)Data, (uint8_t)Length);\n"
                "\tUSART_ITConfig(USART1, USART_IT_TXE, ENABLE);\n"
                "\treturn 1;\n}\n\n"
                "uint8_t Serial_IsTxBusy(void)\n{\n"
                "\tif (Serial_Head != Serial_Tail) return 1;\n"
                "\tif ((USART1->CR1 & USART_CR1_TXEIE) != 0U) return 1;\n"
                "\tif ((USART1->SR & USART_SR_TC) == 0U) return 1;\n"
                "\treturn 0;\n}\n\n"
                "void Serial_FlushTx(uint32_t TimeoutMs)\n{\n"
                "\tuint32_t ms;\n\tuint32_t inner;\n"
                "\tif (TimeoutMs == 0U) TimeoutMs = 50U;\n"
                "\tfor (ms = 0U; ms < TimeoutMs; ms ++)\n\t{\n"
                "\t\tif (!Serial_IsTxBusy()) return;\n"
                "\t\tfor (inner = 0U; inner < 8000U; inner ++)\n\t\t{\n"
                "\t\t\tif (!Serial_IsTxBusy()) return;\n\t\t}\n\t}\n}\n\n"
                "void Serial_SetBaudRate(uint32_t BaudRate)\n{\n"
                "\tUSART_InitTypeDef USART_InitStructure;\n"
                "\tif (BaudRate < 1200U || BaudRate > 921600U) return;\n"
                "\tSerial_FlushTx(50U);\n"
                "\tif (Serial_IsTxBusy()) return;\n"
                "\tUSART_ITConfig(USART1, USART_IT_TXE, DISABLE);\n"
                "\tUSART_ITConfig(USART1, USART_IT_RXNE, DISABLE);\n"
                "\tUSART_Cmd(USART1, DISABLE);\n"
                "\tSerial_Head = 0;\n\tSerial_Tail = 0;\n\tSerial_RxHead = 0;\n\tSerial_RxTail = 0;\n"
                "\tUSART_StructInit(&USART_InitStructure);\n"
                "\tUSART_InitStructure.USART_BaudRate = BaudRate;\n"
                "\tUSART_InitStructure.USART_Mode = USART_Mode_Tx | USART_Mode_Rx;\n"
                "\tUSART_Init(USART1, &USART_InitStructure);\n"
                "\tUSART_Cmd(USART1, ENABLE);\n"
                "\tUSART_ITConfig(USART1, USART_IT_RXNE, ENABLE);\n}\n\n"
                "uint16_t Serial_RxAvailable(void)\n{\n"
                "\treturn (uint16_t)((uint8_t)(Serial_RxHead - Serial_RxTail) & SERIAL_RX_MASK);\n}\n"
            )
            ser_c.write_text(sc_txt, encoding="utf-8")


def build_kit_api_md(modules: list[str]) -> str:
    parts = [
        "# 全栈 API 紧凑速查 (`System/`)\n",
        "> 布尔 API 1 = 成功 / 0 = 失败；状态值和数值按各头注释。先看本表，不明处按需查：py -X utf8 ../../tools/kit_card.py <模块>（工程根目录）。\n",
        "## 1. 母版基础驱动（禁 `OLED_ShowString`，禁 `Serial_Printf`）",
        "- **`Tick.h` / `Delay.h`**：`Tick_Init()`、`Tick_GetMs()`、`Tick_HasElapsed(s, ms)` | `Delay_Init()`、`Delay_us/ms`（主循环禁 `Delay_ms`）",
        "- **`Serial.h`**（RX=256B, `PA10=IPU`, 优先级=1）：`Serial_Init/SendString/SendBytes/SetBaudRate/IsTxBusy/FlushTx/GetRxByte/RxAvailable`",
        "- OLED：Tick_Init、Delay_Init 后调用 OledUi_Init。WaveEx 的 3V/0V 轴标签需另画。",
        "- Capture.h：PA4(ADC1_IN4)，独占 TIM3+ADC1+DMA1_CH1。每周期点数按频段/误差选；未知或测频失锁回低档。Poll 0 等/1 帧/2 异常；持续采集时 **Poll返1无论换不换档必调Capture_Start()**，换档先 SetRate 再 Start；单次采集或主动退出除外。mv/1000 是电压整数部分；saw_dir：+1 缓升，-1 缓降，0 非锯齿。换档仍须覆盖题面所需周期数。",
        "- PhaseSync.h：PA8=输入，PA11=输出，TIM1 与 FreqCap 互斥。需要命令启动时门控 Service；题面仅限方波时加 WAVE_SQUARE。PA8 数字门限和相位须实测。EXTI/USART2 仅安装对应模块时由 stm32f10x_it.c 转发。\n",
        "## 2. 本工程已预装积木",
    ]
    for mod in dict.fromkeys(modules):
        if mod in KIT_API_SECTIONS:
            parts.append(KIT_API_SECTIONS[mod])
    return "\n".join(parts) + "\n"


FLASHSTORE_PAGE_START = 0x0800FC00
FLASHSTORE_PAGE_END = 0x08010000


def check_flashstore_layout(tree: ET.ElementTree, *, reserve: bool = False) -> None:
    """Check (or reserve) the storage page in the supported automatic MDK layout."""
    targets = tree.findall("./Targets/Target")
    if not targets:
        raise ValueError("没有可检查的 Keil 目标")
    for target in targets:
        name = target.findtext("TargetName", "?")
        common = target.find("./TargetOption/TargetCommonOption")
        linker = target.find(".//LDads")
        memories = target.find(".//OnChipMemories")
        if (common is None or common.findtext("Device") != "STM32F103C8" or linker is None or memories is None
                or linker.findtext("umfTarg") != "1" or linker.findtext("useFile") != "0"
                or any((linker.findtext(key) or "").strip() for key in ("ScatterFile", "Misc", "LinkerInputFile"))):
            raise ValueError(f"{name} 使用非常规链接布局，需独立核验参数页 0x0800FC00 后才能保存")
        cpu = common.find("Cpu")
        rom = re.search(r"\bIROM\((0[xX][\da-fA-F]+),\s*(0[xX][\da-fA-F]+)\)", cpu.text or "") if cpu is not None else None
        if not rom or memories.find("IROM") is None or memories.find("OCR_RVCT4") is None:
            raise ValueError(f"{name} 缺少 IROM 配置，无法核验 FlashStore 参数页")

        def limited_size(start: int, size: int) -> int:
            if size == 0 or start >= FLASHSTORE_PAGE_END or start + size <= FLASHSTORE_PAGE_START:
                return size
            if reserve and start < FLASHSTORE_PAGE_START:
                return FLASHSTORE_PAGE_START - start
            raise ValueError(f"{name} 的程序链接区覆盖 FlashStore 页 0x0800FC00..0x0800FFFF")

        start, size = (int(value, 16) for value in rom.groups())
        limit = limited_size(start, size)
        if limit != size:
            cpu.text = cpu.text[:rom.start(2)] + f"0x{limit:08X}" + cpu.text[rom.end(2):]
        for region in memories:
            size_node = region.find("Size")
            start_text = region.findtext("StartAddress")
            if size_node is None or start_text is None:
                continue
            size = int(size_node.text or "0", 0)
            limit = limited_size(int(start_text, 0), size)
            if limit != size:
                size_node.text = f"0x{limit:X}"


def install_kit(proj_dir: Path, modules: list[str]) -> None:
    sys_dir = proj_dir / "System"
    for mod in modules:
        for ext in (".h", ".c"):
            src = KIT_DIR / f"{mod}{ext}"
            if src.exists():
                shutil.copy2(src, sys_dir / src.name)

    uv = proj_dir / "Project.uvprojx"
    tree = ET.parse(uv)
    if "FlashStore" in modules:
        check_flashstore_layout(tree, reserve=True)
    root = tree.getroot()
    for grp in root.iter("Group"):
        gn = grp.find("GroupName")
        if gn is not None and gn.text == "System":
            files = grp.find("Files")
            existing_paths = {fp.text for fp in files.findall("File/FilePath") if fp.text}
            for mod in modules:
                name = f"{mod}.c"
                rel = f".\\System\\{name}"
                if rel in existing_paths:
                    continue
                f = ET.SubElement(files, "File")
                ET.SubElement(f, "FileName").text = name
                ET.SubElement(f, "FileType").text = "1"
                ET.SubElement(f, "FilePath").text = rel
            break
    tree.write(uv, encoding="utf-8", xml_declaration=True)

    (proj_dir / "KIT_API.md").write_text(build_kit_api_md(modules), encoding="utf-8")

    exti = [(f"{mod}.h", f"{mod}_OnExtiIrq") for mod in ("Ultrasonic", "Encoder") if mod in modules]
    transfers = {}
    if exti:
        for vector in ("EXTI0_IRQHandler", "EXTI1_IRQHandler", "EXTI2_IRQHandler", "EXTI3_IRQHandler",
                       "EXTI4_IRQHandler", "EXTI9_5_IRQHandler", "EXTI15_10_IRQHandler"):
            transfers[vector] = exti
    if "Uart2" in modules:
        transfers["USART2_IRQHandler"] = [("Uart2.h", "Uart2_IRQHandler")]
    if "DualCap" in modules:
        transfers["TIM2_IRQHandler"] = [("DualCap.h", "DualCap_IRQHandler")]
    if "PulseGen" in modules:
        transfers["DMA1_Channel3_IRQHandler"] = [("PulseGen.h", "PulseGen_DMA_IRQHandler")]
    if "WaveGen" in modules:
        transfers["TIM3_IRQHandler"] = [("WaveGen.h", "WaveGen_TIM3_IRQHandler")]
    if transfers:
        it_path = proj_dir / "User" / "stm32f10x_it.c"
        it_src = decode_text(it_path.read_bytes()).replace("\r\n", "\n")
        it_path.write_text(_merge_irq_transfers(it_src, transfers), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="从可信模板创建隔离交付工程")
    parser.add_argument("name", help="新工程目录名，例如 qwen4-2025-delivery-01")
    kit_choice = parser.add_mutually_exclusive_group()
    kit_choice.add_argument("--with-kit", action="store_true", help="预装全量可选积木")
    kit_choice.add_argument("--kit", default="", help="在基础骨架上预装逗号分隔的额外积木，例如 exam 或 key,buzzer")
    parser.add_argument("--skeleton", action="store_true", help="兼容旧命令，新工程默认使用干净骨架")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", args.name):
        parser.error("工程名只能使用字母、数字、下划线和连字符")
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", args.name, re.I):
        parser.error("工程名不能使用 Windows 保留设备名")

    modules: list[str] = []
    if args.kit:
        try:
            modules = resolve_kit_modules(args.kit)
        except ValueError as e:
            parser.error(str(e))
    elif args.with_kit:
        modules = list(ALL_KIT_MODULES)

    for req in SKELETON_REQUIRED_MODULES:
        if req not in modules:
            modules.append(req)

    proj_dir = WS_ROOT / "work" / args.name
    vdir = WS_ROOT / "validation" / "contest-sbq" / args.name
    if proj_dir.exists() or vdir.exists():
        print(f"工程或验收目录已存在: {proj_dir} / {vdir}")
        return 1

    proj_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".delivery-", dir=proj_dir.parent) as staging:
        staged_project = Path(staging) / "project"
        try:
            def skip_generated(directory, names):
                if Path(directory) == TEMPLATE_DIR:
                    return {name for name in names if name.casefold() in {d.casefold() for d in GENERATED_KEIL_DIRS}}
                return ()

            shutil.copytree(TEMPLATE_DIR, staged_project, ignore=skip_generated)
            for name in GENERATED_KEIL_DIRS:
                (staged_project / name).mkdir()
            patch_new_project_base(staged_project)
            install_kit(staged_project, modules)
            (staged_project / "User" / "main.c").write_text(SKELETON_MAIN_C, encoding="utf-8")
            (staged_project / "PROJECT_GUIDE.md").write_text(PROJECT_GUIDE_TEXT, encoding="utf-8")
            cards_dir = staged_project / "cards"
            cards_dir.mkdir(parents=True, exist_ok=True)
            (cards_dir / "PLAN.md").write_text(CARD_PLAN_MD, encoding="utf-8")
            (cards_dir / "DO.md").write_text(CARD_DO_MD, encoding="utf-8")
            (cards_dir / "FIX.md").write_text(CARD_FIX_MD, encoding="utf-8")
            (cards_dir / "UART_TEST.md").write_text(CARD_UART_TEST_MD, encoding="utf-8")
            (staged_project / "PROMPTS.txt").write_text(PROMPTS_TXT, encoding="utf-8")
            skill_dir = staged_project / ".agents" / "skills" / "stm32-contest-router"
            skill_dir.mkdir(parents=True, exist_ok=True)
            (skill_dir / "SKILL.md").write_text(BIONIC_ROUTER_SKILL_MD, encoding="utf-8")
            (staged_project / "TASK_SPEC.md").write_text("# 原始题面留档（会话 1 原样写入，禁止缩写）\n\n(待会话 1 写入)\n", encoding="utf-8")
            (staged_project / "ARCH.md").write_text(ARCH_TEMPLATE, encoding="utf-8")
            (staged_project / "oled_layout.json").write_text(OLED_LAYOUT_SAMPLE_JSON, encoding="utf-8")
            bench_md = staged_project / "BENCH.md"
            if bench_md.exists():
                bench_md.unlink()
            (staged_project / "verify_step.py").write_text(VERIFY_STEP_TEMPLATE.replace("__NAME__", args.name), encoding="utf-8")
            vdir.mkdir(parents=True, exist_ok=False)
            try:
                staged_project.rename(proj_dir)
            except OSError:
                vdir.rmdir()  # Only the empty directory just created by this invocation.
                raise
        except (OSError, UnicodeError, ValueError, RuntimeError, ET.ParseError) as error:
            print(f"开题失败（未发布工程）: {error}", file=sys.stderr)
            return 1
    kit_note = f" (kit: {','.join(modules)})" if modules else ""
    print(f"Created isolated project: {proj_dir}{kit_note} [skeleton]")
    print(f"Created validation dir:   {vdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
