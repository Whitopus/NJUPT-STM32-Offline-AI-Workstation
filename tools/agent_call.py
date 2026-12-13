import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

from file_io import keil_deadline, write_text_atomic

root = Path(__file__).resolve().parents[1]
args = sys.argv[1:]
allowed = {"lookup", "topology", "resources", "pwm", "adc-plan", "adc-config", "source-review", "signal-math", "numeric", "wave", "modules", "module-read", "host-test", "host-test-project", "timer-mms", "dma-check", "trigger-check", "timer-period", "pin-check", "audit-claims", "answer-review", "alternative-review", "alternative-check", "verify-timer-call", "keil-build"}
if not args or args[0] not in allowed:
    raise SystemExit("Use a supported workstation operation.")
call_id = uuid4().hex[:12]
input_snapshot = None
input_bytes = None
if "--input" in args:
    try:
        input_file = Path(args[args.index("--input") + 1])
        if not input_file.is_absolute():
            input_file = root / input_file
        if input_file.stat().st_size <= 4_000_000:
            input_bytes = input_file.read_bytes()
            input_snapshot = json.loads(input_bytes.decode("utf-8-sig"))
    except (IndexError, OSError, ValueError, UnicodeError):
        input_bytes = None
if args[0] == "modules":
    code = 0
    output = (root / "modules/README.md").read_text(encoding="utf-8")
    error = ""
elif args[0] == "module-read":
    if args[1:] != ["periodic"]:
        code, output, error = 2, "", "Only the periodic module is available."
    else:
        files = ["modules/timing/Periodic.h", "modules/timing/Periodic.c"]
        code, error = 0, ""
        output = json.dumps({"module": "periodic", "files": {name: (root / name).read_text(encoding="utf-8") for name in files},
                             "verification": "Source retrieval only; run host-test periodic for current host evidence. Board validation is not established."}, ensure_ascii=False)
elif args[0] in {"host-test", "host-test-project"}:
    module_dir = root / "modules/timing"
    if args[0] == "host-test" and args[1:] != ["periodic"]:
        code, output, error = 2, "", "Only the periodic host regression is available."
    elif args[0] == "host-test-project" and (len(args) != 2 or
            not (root / args[1]).resolve().is_relative_to((root / "work/harness-projects").resolve())):
        code, output, error = 2, "", "Project regression must target work/harness-projects."
    else:
        if args[0] == "host-test-project":
            module_dir = (root / args[1]).resolve()
        try:
            proc = subprocess.run([sys.executable, "-X", "utf8", str(root / "tests/test_periodic_host.py"), "--module-dir", str(module_dir)],
                                  cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=90)
            code, output, error = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            code, output, error = 124, "", "Periodic host regression timeout"
        except OSError as exc:
            code, output, error = 2, "", str(exc)
elif args[0] == "keil-build":
    try:
        proc = subprocess.run([sys.executable, "-X", "utf8", str(root / "tools/keil_build.py"), *args[1:]],
                              cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=keil_deadline(args) + 30)
        code, output, error = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        code, output, error = 124, "", "Keil build timeout"
    except OSError as exc:
        code, output, error = 2, "", str(exc)
else:
    try:
        with tempfile.TemporaryDirectory(prefix="stm32-call-") as temp:
            call_args = args.copy()
            if input_bytes is not None:
                staged = Path(temp) / "input.json"
                staged.write_bytes(input_bytes)
                call_args[call_args.index("--input") + 1] = str(staged)
            proc = subprocess.run([sys.executable, "-X", "utf8", str(root / "tools/workstation.py"), *call_args],
                                  cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=15)
        code, output, error = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        code, output, error = 124, "", "Tool timeout"
    except OSError as exc:
        code, output, error = 2, "", str(exc)
ledger = root / "runs/bionic-calls"
record = {"id":call_id, "utc":datetime.now(timezone.utc).isoformat(), "args":args,
          "exit_code":code, "stdout":output, "stderr":error}
if "--input" in args:
    record["input_snapshot"] = input_snapshot
try:
    write_text_atomic(ledger / (call_id + ".json"), json.dumps(record, ensure_ascii=False, indent=2))
except OSError as exc:
    print(json.dumps({"exit_code": 2, "tool_exit_code": code, "error": f"无法归档调用证据：{exc}"}, ensure_ascii=False))
    raise SystemExit(2)
print(json.dumps({"call_id":call_id,"exit_code":code,"result":output[:9000],"error":error[:1000]},ensure_ascii=False))
raise SystemExit(code)
