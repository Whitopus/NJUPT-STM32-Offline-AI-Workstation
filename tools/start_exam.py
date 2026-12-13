import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

WS_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_CFG_PATH = (
    Path.home()
    / ".lmstudio"
    / "apps"
    / "bionic"
    / ".internal"
    / "user-concrete-model-default-config"
    / "unsloth"
    / "Qwen4-35B-A3B-GGUF"
    / "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf.json"
)
CFG_PATH = Path(os.environ["BIONIC_MODEL_CFG"]) if os.environ.get("BIONIC_MODEL_CFG", "").strip() else _DEFAULT_CFG_PATH

EXTRA_MENU = [
    ("1", "dht11", "DHT11 温湿度 (PB15)"),
    ("2", "encoder", "旋转编码器 (PA1/PB11)"),
    ("3", "freqcap", "方波测频占空比 (PA8)"),
    ("4", "flashstore", "掉电保存 FlashStore"),
    ("5", "keymatrix", "4x4 矩阵键盘"),
    ("6", "uart2", "第二串口 USART2 (PA2/PA3)"),
    ("7", "servo", "舵机 SG90 (PA0)"),
    ("8", "motor", "直流电机 (PA6)"),
    ("9", "breath", "呼吸灯 (PA0)"),
    ("10", "mathkit", "定点数学与滤波库 MathKit (PID/卡尔曼/滑动滤波/RMS/查表/三角)"),
    ("11", "dualcap", "双路测频鉴相 (TIM2 PA0/PA1)"),
    ("12", "pulsegen", "定数脉冲串/同步单脉冲 (TIM3 PA6 DMA1_CH3)"),
    ("13", "wavegen", "任意波形发生器 WaveGen (TIM3 PA6 PWM+RC / SPI DAC)"),
]
KEY_TO_MOD = {k: mod for k, mod, _ in EXTRA_MENU}
VALID_MODS = {mod for _, mod, _ in EXTRA_MENU}


def parse_extra_choices(raw: str) -> tuple[bool, list[str]]:
    s = raw.strip().lower()
    if not s:
        return False, []
    if s in ("min", "base", "0"):
        return False, []
    tokens = [t.strip() for t in s.replace("，", ",").replace(" ", ",").split(",") if t.strip()]
    if tokens in (["a"], ["all"]):
        return True, []
    mods: list[str] = []
    for tok in tokens:
        if tok in KEY_TO_MOD:
            mod = KEY_TO_MOD[tok]
        elif tok in VALID_MODS:
            mod = tok
        else:
            raise ValueError(f"未知散件选项: {tok}")
        if mod not in mods:
            mods.append(mod)
    return False, mods


def print_bionic_hint() -> None:
    try:
        d = json.loads(CFG_PATH.read_text(encoding="utf-8-sig"))
        op = {f["key"]: f["value"] for f in d.get("operation", {}).get("fields", [])}
        ld = {f["key"]: f["value"] for f in d.get("load", {}).get("fields", [])}
        ctx = ld.get("llm.load.contextLength")
        rb = op.get("llm.prediction.reasoning.budgetTokens", {})
        checked = rb.get("checked") if isinstance(rb, dict) else None
        val = rb.get("value") if isinstance(rb, dict) else None
        print(f"[Bionic 磁盘默认值] contextLength={ctx} | reasoning.budgetTokens={val} (checked={checked})")
        print("[Bionic] 会话实际加载值在 Bionic 中查看。")
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        print("[Bionic] 未读取到默认本地模型配置文件（可设环境变量 BIONIC_MODEL_CFG 指定，或在 Bionic UI 中手动核对 contextLength/reasoning.budgetTokens）。")


def copy_to_clipboard(text: str) -> bool:
    try:
        r = subprocess.run(
            [shutil.which("pwsh") or "powershell", "-NoProfile", "-Command", "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
            input=text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=3,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="创建独立 Keil/Bionic 工程；带 --name 时全程无交互")
    parser.add_argument("--name", help="工程名，例如 exam-2026-01；提供后未指定选项使用默认值")
    parser.add_argument("--mode", choices=("skeleton", "scope"), help="默认 skeleton；scope 同样用干净骨架，额外预装 MathKit")
    parser.add_argument("--extras", help="默认 all；min 为基础包，或传编号/模块名，如 1,2 或 dht11,freqcap")
    clip = parser.add_mutually_exclusive_group()
    clip.add_argument("--clip", action="store_true", help="复制 PLAN 开头到剪贴板")
    clip.add_argument("--no-clip", action="store_true", help="禁止复制；带 --name 时默认禁止")
    parser.add_argument("--skip-check", action="store_true", help="跳过 Bionic 磁盘配置提示")
    args = parser.parse_args()
    if args.name is not None and not args.name.strip():
        parser.error("--name 不能为空")
    interactive = args.name is None
    name, mode, extras_raw = args.name, args.mode, args.extras

    if interactive:
        try:
            default_name = datetime.now().strftime("exam-%m%d-%H%M")
            name = input(f"1) 工程名 [默认 {default_name}]: ").strip() or default_name
            if mode is None:
                choice = input("2) 题型 [1=综合骨架 (默认) / 2=示波采集]: ").strip()
                if choice not in ("", "1", "2"):
                    parser.error("题型只接受 1 或 2")
                mode = "scope" if choice == "2" else "skeleton"
            if extras_raw is None:
                print("3) 附加积木编号/名称 [all=全装 (默认) / min=基础]")
                for index, mod, description in EXTRA_MENU:
                    print(f"   {index:>2} {mod:<10} {description}")
                extras_raw = input("   选择: ")
        except (EOFError, KeyboardInterrupt):
            print("开题已取消，未创建工程。", file=sys.stderr)
            return 2

    mode = mode or "skeleton"
    try:
        use_all, extra_mods = parse_extra_choices((extras_raw or "all").strip() or "all")
    except ValueError as error:
        parser.error(str(error))
    if mode == "scope" and not use_all and "mathkit" not in extra_mods:
        extra_mods.append("mathkit")
    if not args.skip_check:
        print_bionic_hint()

    cmd = [sys.executable, "-X", "utf8", str(WS_ROOT / "tools" / "new_delivery.py"), name]
    if use_all:
        cmd.append("--with-kit")
    else:
        kit_list = ["exam"] + extra_mods
        cmd.extend(["--kit", ",".join(kit_list)])

    try:
        res = subprocess.run(cmd)
    except OSError as error:
        print(f"无法启动开题工具：{error}", file=sys.stderr)
        return 2
    if res.returncode != 0:
        return res.returncode

    proj_dir = WS_ROOT / "work" / name
    s1_prompt = "PLAN："
    copied = False
    if args.clip or (not args.no_clip and interactive):
        copied = copy_to_clipboard(s1_prompt)

    print("\n=== 开题完成 ===")
    print(f"Bionic 工程目录 : {proj_dir}")
    print(f"Keil 工程文件   : {proj_dir / 'Project.uvprojx'}")
    print(f"内置路由 Skill  : {proj_dir / '.agents' / 'skills' / 'stm32-contest-router' / 'SKILL.md'}")
    print("会话 1          : PLAN：[直接敲题面]")
    print("确认方案        : 确认：已核对资源/实物，继续任务 X（有待确认项先说明）")
    print("会话 2/3/4      : DO 只实现【任务 X】")
    print("上板排障        : FIX：[实板现象]")
    print("临时换脚        : REWIRE：[原脚改新脚]")
    if args.clip and not copied:
        print("[剪贴板] 复制失败，可直接在 Bionic 输入 PLAN：")
    if copied:
        print("(已复制 `PLAN：` 到剪贴板，在 Bionic 会话 1 Ctrl+V 后直接打题面)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
