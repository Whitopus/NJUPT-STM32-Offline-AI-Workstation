import json
from pathlib import Path
import math
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import workstation as w
from keil_build import parse_summary, beneath
from quality import evaluate


class WorkstationTests(unittest.TestCase):
    def test_arithmetic_history(self):
        cases = [("add", "1.125", "0.125", "1.250"), ("divide", "320", "640", "0.5"),
                 ("divide", "320", "160", "2")]
        for operation, a, b, expected in cases:
            with self.subTest(a=a, b=b):
                self.assertEqual(w.numeric(operation, a, b)["value"], expected)
        with self.assertRaises(ValueError):
            w.numeric("divide", 1, 0)

    def test_signal_units(self):
        self.assertEqual(w.signal_math("square-mean", 0.5, 2.0, 50)["mean_v"], 1.25)
        phase = w.signal_math("phase", 15, 1000)
        self.assertAlmostEqual(phase["signed_deg"], 5.4)
        self.assertAlmostEqual(phase["period_percent"], 1.5)

    def test_timer_outputs_and_rounded_edge(self):
        for frequency, duty in [(1, 99), (1500, 50), (2000, 1), (5000, 5), (4500, 0), (1125, 100)]:
            with self.subTest(frequency=frequency, duty=duty):
                result = w.pwm(72_000_000, frequency, duty)
                self.assertLessEqual(result["psc"], 65535)
                self.assertLessEqual(result["arr"], 65535)
                self.assertLessEqual(result["ccr"], 65535)
                self.assertAlmostEqual(result["actual_hz"], frequency, delta=0.01)
                self.assertAlmostEqual(result["actual_duty_percent"], duty, delta=0.02)
        result = w.pwm(72_000_000, 1500, 50)
        self.assertEqual((result["psc"], result["arr"], result["ccr"]), (0, 47999, 24000))

    def test_slowest_input_drives_memory(self):
        plan = w.adc_plan(72e6, 6, 55.5, 20e3, 50, 5, 4096)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["samples"], 2001)
        self.assertEqual(plan["one_window_bytes"], 4002)
        self.assertAlmostEqual(plan["conversion_us"], 5.6666666667)
        self.assertFalse(w.adc_plan(72e6, 4, 239.5, 100e3, 50, 5, 4096)["ok"])

    def test_chip_triggers_and_bus_references(self):
        rows = w.lookup("TIM2_TRGO")["matches"]
        self.assertEqual(rows[0]["id"], "adc-trigger")
        for query in ["TIM6", "12 位 ADC", "APB2", "USART2", "oled", "示波器排版", "rgb", "dht11", "矩阵键盘"]:
            references = w.lookup(query)["matches"]
            self.assertTrue(references)
            for row in references:
                target_file = ROOT / "knowledge" / row["file"]
                if row["file"].startswith("official/") and not target_file.is_file():
                    readme = ROOT / "knowledge/official/README.md"
                    self.assertTrue(readme.is_file())
                    self.assertIn(Path(row["file"]).name, readme.read_text(encoding="utf-8"))
                else:
                    self.assertTrue(target_file.is_file())
        plan = [{"instance":"ADC1","group":"regular","trigger":"TIM2_TRGO"}]
        self.assertFalse(w.resources(w.PROFILE["part"], adc=plan)["ok"])
        plan[0]["group"] = "injected"
        self.assertTrue(w.resources(w.PROFILE["part"], adc=plan)["ok"])
        plan[0].update(group="regular",trigger="TIM3_TRGO")
        self.assertTrue(w.resources(w.PROFILE["part"], adc=plan)["ok"])

    def test_conflicts(self):
        result = w.resources(w.PROFILE["part"],
            pins=[{"owner":"button","pin":"PA7","function":"GPIO"}, {"owner":"pwm","pin":"PA7","function":"TIM3_CH2"},
                  {"owner":"serial","pin":"PA2","function":"USART1_TX"}],
            dma=[{"request":"ADC1","channel":"DMA1_CH1"}, {"request":"TIM4_CH1","channel":"DMA1_CH1"}],
            timers=[{"timer":"TIM2","channel":1,"psc":0,"arr":23999}, {"timer":"TIM2","channel":2,"psc":0,"arr":1536},
                    {"timer":"TIM6","channel":1,"psc":0,"arr":70000}])
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["issues"]), 6)

    def test_unknown_dma_does_not_match_null_channel(self):
        result = w.resources(w.PROFILE["part"], dma=[{"request":"ADC2", "channel":None}])
        self.assertFalse(result["ok"])
        self.assertTrue(any("Unexpected DMA mapping" in item for item in result["issues"]))

    def test_topology_and_unrecognized_branch(self):
        args = json.loads((ROOT / "examples/divider-rc.json").read_text(encoding="utf-8"))
        result = w.topology(**args)
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["nominal_ratio"], .6)
        self.assertGreater(result["adc_max_v"], 3)
        self.assertLess(result["adc_max_v"], 3.3)
        args["netlist"]["vin_min_v"] = -0.2
        self.assertFalse(w.topology(**args)["ok"])
        args["netlist"]["components"][2]["nodes"] = ["VIN", "PA4"]
        with self.assertRaises(ValueError):
            w.topology(**args)

    def test_rc_high_pass_and_missing_opamp_limits(self):
        settings = json.loads((ROOT / "examples/opamp.json").read_text(encoding="utf-8"))
        circuit = settings["netlist"]
        result = w.topology(circuit)
        self.assertEqual(result["gain_v_per_v"], 3)
        self.assertTrue(result["ok"])
        circuit["vin_max_v"] = 1.4
        self.assertFalse(w.topology(circuit)["ok"])
        circuit["components"][-1].pop("limits")
        self.assertFalse(w.topology(circuit)["ok"])
        branch = {"source_node":"A","output_node":"B","reference_node":"G",
                  "frequency_hz":1/(2*math.pi*0.001),
                  "components":[{"kind":"C","nodes":["A","B"],"value_si":1e-6},
                                {"kind":"R","nodes":["B","G"],"value_si":1000}]}
        filtered = w.topology(branch)
        self.assertEqual(filtered["topology"], "RC high-pass")
        self.assertAlmostEqual(filtered["gain_v_per_v"], math.sqrt(.5))
        self.assertAlmostEqual(filtered["phase_deg"], 45)

    def test_new_wave_parameters(self):
        frequency = 137.3
        samples = [round(1700 + 900 * math.sin(2 * math.pi * frequency * i / 20000)) for i in range(2048)]
        result = w.wave(samples, 20e3, 3.3)
        self.assertAlmostEqual(result["frequency_hz"], frequency, delta=0.2)
        self.assertAlmostEqual(result["sample_peak_to_peak_v"], 1800 / 4095 * 3.3)
        self.assertIsNone(w.wave([100] * 100, 20000, 3.3)["frequency_hz"])

    def test_keil_flash_ram_are_different(self):
        errors, warnings, size = parse_summary('Program Size: Code=20 RO-data=30 RW-data=40 ZI-data=70\n - 0 Error(s), 2 Warning(s).')
        self.assertEqual((errors,warnings), (0,2))
        self.assertEqual(size["flash_image_bytes"], 90)
        self.assertEqual(size["static_ram_bytes"], 110)
        self.assertIsNone(parse_summary("Target not created.")[2])

    def test_gate_cannot_promote_without_evidence(self):
        plan = json.loads((ROOT / "examples/demo-plan.json").read_text(encoding="utf-8"))
        review = evaluate(plan, False)
        self.assertTrue(review["ok"])
        self.assertEqual(review["pending_functional_requirements"], ["GPIO","SERIAL","PWM","ADC"])
        plan["requirements"][0]["state"] = "board_pass"
        self.assertFalse(evaluate(plan, False)["ok"])

    def test_build_directory_boundary(self):
        with self.assertRaises(ValueError):
            beneath(ROOT / "knowledge", ROOT / "work")
        with self.assertRaises(ValueError):
            beneath(ROOT / "work", ROOT / "work")

    def test_keil_prunes_unreadable_generated_dirs_before_descent(self):
        import os
        import tempfile
        from unittest.mock import patch
        from keil_build import GENERATED_KEIL_DIRS, snapshot_project, stage_path

        with tempfile.TemporaryDirectory(prefix="考场 构建-") as temp:
            root = Path(temp)
            work, stage = root / "示例工程", root / "独立构建"
            work.mkdir()
            (work / "User").mkdir()
            (work / "User" / "测试.c").write_bytes(b"void task(void) {}")
            blocked = {work / d for d in (*GENERATED_KEIL_DIRS, "Debug Output")}
            for path in blocked:
                path.mkdir()
            (work / ".editor.lock").write_bytes(b"locked")
            old_scandir = os.scandir
            old_lstat = Path.lstat

            def scandir(path):
                if Path(path) in blocked:
                    raise PermissionError("simulated Windows access denied")
                return old_scandir(path)

            def lstat(path):
                if path in blocked or path.suffix == ".lock":
                    raise PermissionError("simulated Windows sharing violation")
                return old_lstat(path)

            with patch("os.scandir", side_effect=scandir), patch.object(Path, "lstat", lstat):
                snapshot_project(work, stage, {stage_path(work, r"Debug Output", "output")})
            self.assertEqual(list(stage.iterdir()), [stage / "User"])
            self.assertTrue((stage / "User" / "测试.c").exists())
            self.assertEqual(stage_path(work, r"User\测试.c", "source"), work / "User" / "测试.c")
            for path in (str(work / "User" / "测试.c"), "../elsewhere", "NUL.txt", "C:relative.c"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    stage_path(work, path, "source")

    def test_task_build_deadline_and_nonzero_output_preserved(self):
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        import task_call

        with tempfile.TemporaryDirectory() as temp:
            reply = SimpleNamespace(stdout="无法读取", stderr="访问被拒绝", returncode=7)
            with patch.object(task_call, "TASKS", Path(temp)), patch.object(task_call.subprocess, "run", return_value=reply) as run:
                result, code = task_call.invoke("permission-test", ["keil-build", "test.uvprojx", "--timeout=120"])
            self.assertEqual(code, 7)
            self.assertIn("访问被拒绝", result["tool"]["stderr"])
            self.assertGreater(run.call_args.kwargs["timeout"], 120)
            self.assertFalse(list((Path(temp) / "permission-test").glob("*.tmp")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
