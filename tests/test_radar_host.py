import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CASES = ["running", "stopped", "fragmented", "consecutive", "malformed", "tx-bounds"]


def function(source, name):
    start = re.search(r"^(?:static )?\w+ " + re.escape(name) + r"\([^;\n]*\)\s*\{", source, re.M)
    if not start:
        raise ValueError(f"Function not found: {name}")
    # Fixture targets these specific checked-in functions, whose comments and string literals contain no braces.
    depth = 1
    for match in re.finditer(r"[{}]", source[start.end():]):
        depth += 1 if match[0] == "{" else -1
        if not depth:
            return source[start.start():start.end() + match.end()]
    raise ValueError(f"Function closing brace not found: {name}")


def evaluate(project):
    radar = (project / "App/RadarApp.c").read_text(encoding="utf-8")
    serial = (project / "System/Serial.c").read_text(encoding="utf-8")
    radar_state = radar.split("/*命令解析状态机", 1)[1].split("\n", 1)[1].split("static uint8_t RadarApp_InHold", 1)[0]
    tx_state = re.search(r"^#define SERIAL_BUFFER_SIZE.*?^static uint32_t Serial_DropCount[^\n]*", serial, re.M | re.S)[0]
    tx_state = re.sub(r"^#define SERIAL_RX_.*\n", "", tx_state, flags=re.M)
    fragments = [tx_state, radar_state]
    fragments += [function(serial, name) for name in ("Serial_GetTxFreeBytes", "Serial_TxPut", "Serial_SendString")]
    fragments += [function(radar, name) for name in ("RadarApp_WriteNumber", "RadarApp_WriteAngle",
                  "RadarApp_WriteDistance", "RadarApp_SendStatusReport", "RadarApp_CommandTask")]
    template = (ROOT / "tests/radar_harness.c").read_text(encoding="utf-8")
    program = template.replace("/* PRODUCTION CODE */", "\n\n".join(fragments))
    return compile_cases(program, CASES)


def compile_cases(program, cases):
    finder = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    found = subprocess.check_output([str(finder), "-latest", "-find", "VC\\Auxiliary\\Build\\vcvars64.bat"],
                                    text=True, timeout=10, creationflags=FLAGS).splitlines()
    if not found:
        raise RuntimeError("Visual C++ x64 developer tools are required for the host C regression")
    with tempfile.TemporaryDirectory(prefix="stm32-regression-") as temp:
        path = Path(temp)
        (path / "radar.c").write_text(program, encoding="utf-8")
        (path / "build.cmd").write_text('@echo off\ncall "%~1" >nul\nif errorlevel 1 exit /b 1\n'
                                        'cl /nologo /utf-8 /std:c11 /TC radar.c /Fe:radar.exe\n', encoding="ascii")
        compile = subprocess.run(["cmd.exe", "/d", "/c", "build.cmd", found[0]], cwd=path,
                                 capture_output=True, timeout=60, creationflags=FLAGS)
        if compile.returncode:
            raise RuntimeError(compile.stdout.decode(errors="replace") + compile.stderr.decode(errors="replace"))
        results = {}
        for case in cases:
            run = subprocess.run([str(path / "radar.exe"), case], capture_output=True, timeout=5, creationflags=FLAGS)
            results[case] = {"ok": run.returncode == 0, "detail": run.stderr.decode(errors="replace").strip()}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=ROOT / "work/test-08c")
    args = parser.parse_args()
    cases = evaluate(args.project)
    print(json.dumps(cases, indent=2))
    raise SystemExit(0 if all(case["ok"] for case in cases.values()) else 1)
