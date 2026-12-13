import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "runs" / "bionic-calls"


def check(manifest):
    start = datetime.fromisoformat(manifest["started_utc"].replace("Z", "+00:00"))
    if start.tzinfo is None:
        raise ValueError("started_utc must include timezone")
    issues = []
    checks = []
    for claim in manifest["claims"]:
        call_id = claim["call_id"]
        if not re.fullmatch(r"[0-9a-f]{12}", call_id):
            raise ValueError("Invalid call_id")
        record = json.loads((LEDGER / (call_id + ".json")).read_text(encoding="utf-8"))
        if record["id"] != call_id or datetime.fromisoformat(record["utc"]) < start:
            issues.append(f"{call_id}: call does not belong to this time window")
            continue
        if record["exit_code"] not in (0, 1):
            issues.append(f"{call_id}: tool call failed")
            continue
        if record["args"] != claim["expected_args"]:
            issues.append(f"{call_id}: input arguments differ from the stated task")
            continue
        if "expected_input" in claim and ("input_snapshot" not in record or record["input_snapshot"] != claim["expected_input"]):
            issues.append(f"{call_id}: recorded input content differs from the stated task")
            continue
        result = json.loads(record["stdout"])
        if record["exit_code"] == 1 and (not isinstance(result, dict) or result.get("ok") is not False or "error" in result):
            issues.append(f"{call_id}: exit 1 without a valid negative check result")
            continue
        value = result
        for key in claim["result_path"]:
            value = value[key]
        passed = value == claim["answer_value"]
        if not passed:
            issues.append(f"{call_id}: claimed answer does not match tool result")
        checks.append({"call_id": call_id, "passed": passed, "actual": value})
    if not manifest["claims"]:
        issues.append("No claims to verify")
    return {"ok": not issues, "issues": issues, "checks": checks,
            "limits": "User must compare claimed arguments and answer with original problem and actual Bionic response; time window alone does not prove session identity."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check a declared answer against a fresh, successful tool result.")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        result = check(json.loads(args.manifest.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        result = {"ok": False, "issues": [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
