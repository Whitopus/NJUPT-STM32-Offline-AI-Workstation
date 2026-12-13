import argparse
import hashlib
import json
import msvcrt
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from file_io import keil_deadline, write_text_atomic

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "runs" / "tasks"


def invoke(task_id, args):
    if not task_id or len(task_id) > 48 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in task_id):
        raise ValueError("task ID must contain ASCII letters, numbers, - or _")
    if not args:
        raise ValueError("provide a tool command")
    task_dir = TASKS / task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    lock_path = task_dir / "lock"
    with lock_path.open("a+b") as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return {"ok": False, "failure": "task is already running"}, 3
        try:
            state_path = task_dir / "state.json"
            state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"history":[]}
            fingerprint = {"args":args}
            if "--input" in args:
                index = args.index("--input")
                if index + 1 < len(args):
                    input_path = Path(args[index + 1])
                    if not input_path.is_absolute():
                        input_path = ROOT / input_path
                    if input_path.is_file() and input_path.stat().st_size <= 4_000_000:
                        fingerprint["input_sha256"] = hashlib.sha256(input_path.read_bytes()).hexdigest()
            key = hashlib.sha256(json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            recent = state["history"][-2:]
            if len(recent) == 2 and all(item["key"] == key and item["exit_code"] not in (0, 1) for item in recent):
                return {"ok": False, "failure": "identical tool command failed twice; change inputs or diagnose"}, 3
            timeout = 25
            if args[0] == "keil-build":
                timeout = keil_deadline(args) + 50
            elif args[0] in {"host-test", "host-test-project"}:
                timeout = 110
            try:
                proc = subprocess.run([sys.executable, "-X", "utf8", str(ROOT/"tools/agent_call.py"), *args],
                                      cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
                code = proc.returncode
                payload = json.loads(proc.stdout)
                if not isinstance(payload, dict):
                    raise ValueError("tool result is not a JSON object")
            except subprocess.TimeoutExpired:
                payload, code = {"error": "tool process timed out"}, 124
            except ValueError:
                payload = {"error": "tool returned invalid JSON", "stderr": proc.stderr[:500],
                           "stdout": proc.stdout[:500]}
                code = proc.returncode or 2
            except OSError as exc:
                payload, code = {"error": str(exc)}, 2
            state["history"].append({"utc":datetime.now(timezone.utc).isoformat(), "key":key,
                                     "args":args, "exit_code":code, "call_id":payload.get("call_id"),
                                     "error":payload.get("error", "")})
            write_text_atomic(state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            return {"ok":code == 0, "task_id":task_id, "tool":payload, "state":str(state_path)}, code
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description="Run a local workstation tool with persistent task evidence.")
    parser.add_argument("task_id")
    parser.add_argument("tool_args", nargs=argparse.REMAINDER)
    args=parser.parse_args()
    try:
        result, code = invoke(args.task_id,args.tool_args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        result, code = {"ok":False,"failure":str(exc)}, 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(code)
