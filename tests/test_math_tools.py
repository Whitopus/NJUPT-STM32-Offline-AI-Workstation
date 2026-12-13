import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALC_PY = ROOT / "tools" / "math_calc.py"


def run_calc(*args: str) -> tuple[int, dict]:
    r = subprocess.run([sys.executable, "-X", "utf8", str(CALC_PY), "--json", *args], capture_output=True, text=True)
    return r.returncode, json.loads(r.stdout)


class MathToolsTests(unittest.TestCase):
    def test_eval_safe_and_injection_blocked(self):
        rc, d = run_calc("eval", "sqrt(3**2 + 4**2) * 2")
        self.assertEqual(rc, 0)
        self.assertAlmostEqual(d["value"], 10.0)

        rc_bad, d_bad = run_calc("eval", "__import__('os').system('echo hi')")
        self.assertNotEqual(rc_bad, 0)
        self.assertFalse(d_bad["ok"])

    def test_timer_divider_rc_ntc_lut_notes_fit(self):
        rc, d = run_calc("timer", "--hz", "1000", "--duty", "25")
        self.assertEqual(rc, 0)
        self.assertAlmostEqual(d["actual_hz"], 1000.0, places=3)

        rc, d = run_calc("divider", "--vin-max", "12", "--r1", "30000", "--r2", "10000")
        self.assertEqual(rc, 0)
        self.assertTrue(d["safe_for_stm32_adc"])
        self.assertAlmostEqual(d["vout_max_v"], 3.0, places=3)

        rc_over, d_over = run_calc("divider", "--vin-max", "12", "--r1", "10000", "--r2", "10000")
        self.assertEqual(rc_over, 1)
        self.assertFalse(d_over["safe_for_stm32_adc"])

        rc, d = run_calc("rc", "--r", "1000", "--c", "1e-6", "--hz", "159.155")
        self.assertEqual(rc, 0)
        self.assertAlmostEqual(d["lp_db"], -3.01, delta=0.1)

        rc, d = run_calc("ntc", "--tmin", "0", "--tmax", "50", "--step", "25")
        self.assertEqual(rc, 0)
        self.assertEqual(d["count"], 3)
        self.assertIn("MathKit_LutInterp", d["c_code"])

        rc, d = run_calc("lut", "--kind", "sin", "--n", "16", "--min", "0", "--max", "1000")
        self.assertEqual(rc, 0)
        self.assertEqual(len(d["values"]), 16)

        rc, d = run_calc("notes", "--octave", "4")
        self.assertEqual(rc, 0)
        self.assertEqual(d["notes_hz"]["6(A)"], 440)

        rc, d = run_calc("fit", "--points", "0:10,10:30,20:50", "--scale", "1000")
        self.assertEqual(rc, 0)
        self.assertEqual(d["k_scaled"], 2000)
        self.assertEqual(d["b_scaled"], 10000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
