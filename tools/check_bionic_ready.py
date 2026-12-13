import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_CFG_PATH = Path.home() / ".lmstudio" / "apps" / "bionic" / ".internal" / "user-concrete-model-default-config" / "unsloth" / "Qwen4-35B-A3B-GGUF" / "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf.json"
CFG_PATH = Path(os.environ["BIONIC_MODEL_CFG"]) if os.environ.get("BIONIC_MODEL_CFG", "").strip() else DEFAULT_CFG_PATH
LOG_DIR = Path.home() / ".lmstudio" / "apps" / "bionic" / "server-logs"


def main():
    ctx = None
    print("=== 1. Qwen4 独立配置 JSON ===")
    if CFG_PATH.exists():
        d = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        op = {f["key"]: f["value"] for f in d.get("operation", {}).get("fields", [])}
        ld = {f["key"]: f["value"] for f in d.get("load", {}).get("fields", [])}
        rb = op.get("llm.prediction.reasoning.budgetTokens", {})
        ctx = ld.get("llm.load.contextLength")
        cpu_moe = ld.get("llm.load.numCpuExpertLayersRatio")
        print(f"  contextLength = {ctx} (目标: 65536)")
        print(f"  numCpuExpertLayersRatio = {cpu_moe} (目标: >=0.80)")
        print(f"  reasoning.budgetTokens = {rb} (目标: checked=True, value<=4096)")
        if not (isinstance(rb, dict) and rb.get("checked")):
            print("  [WARN] reasoning.budgetTokens 未勾选，请在 Bionic UI 勾选或重启 Bionic！")
    else:
        print(f"  [MISS] 未找到配置文件: {CFG_PATH}")

    print("\n=== 2. llama-server 实效参数与资源 ===")
    ps_exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
    ps_cmd = "Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | Select-Object -ExpandProperty CommandLine"
    try:
        r = subprocess.run([ps_exe, "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
        cmdline = r.stdout.strip()
    except OSError:
        cmdline = ""
    if cmdline:
        m = re.search(r"--ctx-size\s+(\d+)", cmdline)
        run_ctx = int(m.group(1)) if m else None
        print(f"  llama-server --ctx-size = {run_ctx if run_ctx is not None else '未知'}")
        if isinstance(ctx, int) and run_ctx is not None and run_ctx != ctx:
            print("  [INFO] 当前运行中的 llama-server 仍为旧参数，重启 Bionic 或重新加载模型后生效")
    else:
        print("  [INFO] llama-server.exe 当前未运行")

    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.free,memory.total", "--format=csv,noheader"], capture_output=True, text=True)
        if gpu.returncode == 0:
            print(f"  VRAM (used, free, total) = {gpu.stdout.strip()}")
    except FileNotFoundError:
        print("  [INFO] 未检测到 nvidia-smi")

    print("\n=== 3. 最近 Bionic 会话日志健康度 ===")
    logs = sorted(LOG_DIR.rglob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True) if LOG_DIR.exists() else []
    if logs:
        latest = logs[0]
        lines = latest.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]
        max_tok = 0
        max_gen = 0
        for l in lines:
            mt = re.search(r"n_tokens\s*=\s*(\d+)", l)
            if mt:
                max_tok = max(max_tok, int(mt.group(1)))
            mg = re.search(r"eval time\s*=.*?/\s*(\d+)\s+tokens", l)
            if mg:
                max_gen = max(max_gen, int(mg.group(1)))
        print(f"  最新日志: {latest.name} | 近期峰值上下文={max_tok} | 近期单轮最大生成={max_gen}")
        if max_gen > 5000:
            print("  [INFO] 单轮生成 >5000 tokens；总输出包含思考与最终回答，不能据此判断思考预算是否生效。")
        if isinstance(ctx, int) and max_tok > ctx * 0.9:
            print("  [WARN] 最新日志样本超过已配置上下文的 90%；请确认日志对应当前实例。")
    else:
        print("  [INFO] 未找到 server-logs")

    print("\n=== 4. Bionic 全局旧版 STM32 Skill 冲突检查 ===")
    skills_dir = Path.home() / ".lmstudio" / "skills"
    bionic_settings = Path.home() / ".lmstudio" / "apps" / "bionic" / ".internal" / "settings.json"
    disabled_paths: set[str] = set()
    if bionic_settings.exists():
        try:
            sd = json.loads(bionic_settings.read_text(encoding="utf-8"))
            for ov in sd.get("skills", {}).get("globalSkillOverrides", []):
                if isinstance(ov, dict) and ov.get("enabled") is False and ov.get("path"):
                    disabled_paths.add(str(Path(ov["path"]).resolve()).lower())
        except Exception:
            pass
    active_old: list[str] = []
    if skills_dir.exists():
        for d in sorted(skills_dir.iterdir()):
            if d.is_dir() and d.name.lower().startswith("stm32-"):
                sm = d / "SKILL.md"
                if sm.exists() and str(sm.resolve()).lower() not in disabled_paths:
                    active_old.append(d.name)
    if active_old:
        print(f"  [WARN] 检测到全局旧版 Skill 仍启用: {', '.join(active_old)}")
        print("         请赛前在 Bionic「Settings -> Skills」关闭，防止与工程内置 stm32-contest-router 打架！")
    else:
        print("  [OK] 无开启中的旧版全局 STM32 Skill")


if __name__ == "__main__":
    main()
