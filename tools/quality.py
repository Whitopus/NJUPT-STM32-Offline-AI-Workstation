import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from keil_build import ROOT, beneath, build, WORK
from workstation import OPERATIONS, PROFILE, lookup
from check_claims import check as check_claims


def evaluate(plan, run_build):
    issues, checked = [], {}
    if plan["part"] != PROFILE["part"]:
        raise ValueError("Plan must target STM32F103C8T6")
    rows = plan["requirements"]
    if not rows:
        raise ValueError("List the scored requirements before implementing")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Requirement IDs must be unique")
    for row in rows:
        if not row["expect"].strip() or not row["test"].strip():
            issues.append(f"{row['id']}: missing observable expectation or test")
        if row["state"] not in {"planned", "host_pass", "board_pending", "board_pass", "failed"}:
            raise ValueError(f"{row['id']}: unknown validation state")
        if row["state"] in {"host_pass", "board_pass"} and not row.get("evidence"):
            issues.append(f"{row['id']}: passing claim lacks an evidence entry")
        if row["state"] == "failed":
            issues.append(f"{row['id']}: acceptance test failed")
    verified = {}
    for query in plan["source_queries"]:
        matches = lookup(query[:200])["matches"]
        if not matches:
            issues.append(f"No local reference for {query}")
        verified[query] = matches
    if not verified:
        issues.append("No local source lookup was requested")
    for required in plan.get("source_requirements", []):
        query, fact_id = required["query"], required["fact_id"]
        result = lookup(query)
        relevant = [row for row in result["matches"] if row["id"] == fact_id]
        if not relevant:
            issues.append(f"No matching evidence for {query}: {fact_id}")
        if any(row["channel"] is None for row in result["dma_request_mappings"]):
            issues.append(f"Unresolved DMA request in query: {query}")
        verified[query] = result
    claims_result = None
    if "claims_manifest" in plan:
        claims_result = check_claims(plan["claims_manifest"])
        if not claims_result["ok"]:
            issues.extend(f"claims: {item}" for item in claims_result["issues"])
    for name, arguments in plan.get("calculations", {}).items():
        if name not in OPERATIONS:
            raise ValueError(f"Unknown calculation: {name}")
        result = OPERATIONS[name](**arguments)
        checked[name] = result
        if not result.get("ok", True):
            details = result.get("issues") or result.get("findings") or []
            if name == "alternative-review":
                details = [f"{row['request']}: {issue}" for row in result["alternatives"] for issue in row["issues"]]
            issues.extend(f"{name}: {item}" for item in details)
            if not details:
                issues.append(f"{name}: check did not pass; inspect result and scope")
    build_result = None
    if run_build and not issues:
        project = beneath(WORK / plan["project"], WORK)
        build_result = build(project, plan.get("target"))
        if not build_result["ok"]:
            issues.append(build_result.get("failure", "Keil build failed"))
    unresolved = [row["id"] for row in rows if row["state"] not in {"host_pass", "board_pass"}]
    return {"ok": not issues, "acceptance_complete": False,
            "declared_requirements_complete": not issues and not unresolved,
            "acceptance_note": "Declarations and evidence are not independently verified; this gate cannot certify acceptance.",
            "issues": issues, "source_queries": verified, "calculations": checked,
            "build": build_result, "claims_check": claims_result, "pending_functional_requirements": unresolved,
            "board_status": {row["id"]: row["state"] for row in rows},
            "limits": "Search hits are not proof of model use. Pass records are declarations; physical board validation and semantic claim review remain necessary."}


def main():
    parser = argparse.ArgumentParser(description="Run local evidence checks and persist a task plan and its result.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        result = evaluate(plan, args.build)
        run = ROOT / "runs" / ("review-" + uuid4().hex[:12])
        run.mkdir(parents=True)
        for name, payload in (("plan.json", plan), ("review.json", result)):
            (run / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        summary = {key: value for key, value in result.items() if key != "source_queries"}
        summary["review"] = str(run / "review.json")
        print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if result["ok"] else 1
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
