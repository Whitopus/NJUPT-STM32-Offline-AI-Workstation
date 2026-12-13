import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUITES = [
    "tests/test_contest_kit_host.py",
    "tests/test_math_tools.py",
    "tests/test_workflow_cards.py",
    "tests/test_oled_tools.py",
    "tests/test_workstation.py",
    "tests/test_dma_lookup.py",
    "tests/test_board_profile.py",
]


def main() -> int:
    failed = []
    total_t0 = time.perf_counter()
    for rel in SUITES:
        t0 = time.perf_counter()
        print(f"=== RUN {rel} ===", flush=True)
        proc = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / rel)], cwd=ROOT)
        dt = time.perf_counter() - t0
        status = "PASS" if proc.returncode == 0 else f"FAIL (exit={proc.returncode})"
        print(f"=== {status} {rel} ({dt:.2f}s) ===\n", flush=True)
        if proc.returncode != 0:
            failed.append(rel)

    total_dt = time.perf_counter() - total_t0
    passed = len(SUITES) - len(failed)
    print(f"SUMMARY: {passed}/{len(SUITES)} suites passed in {total_dt:.2f}s")
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
