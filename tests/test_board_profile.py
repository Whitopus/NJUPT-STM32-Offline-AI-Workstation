import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from board_profile import load_board_profile  # noqa: E402
from stm32_hw_audit import audit_main_c  # noqa: E402


class BoardProfileTests(unittest.TestCase):
    def _audit_code(self, code: str, profile: dict | None = None) -> list[str]:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "User").mkdir()
            main_c = proj / "User" / "main.c"
            main_c.write_text(code, encoding="utf-8")
            return audit_main_c(main_c, board_profile=profile)

    def test_default_profile_blocks_oled_pins_and_dac(self):
        code_pb5 = "void f(void) { GPIO_InitTypeDef g; RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE); GPIO_Init(GPIOB, &g); GPIO_SetBits(GPIOB, GPIO_Pin_5); }\n"
        self.assertTrue(any("HW_OLED_BLOCKED_PIN" in x for x in self._audit_code(code_pb5)))
        code_dac = "void f(void) { DAC_Init(DAC_Channel_1, 0); }\n"
        self.assertTrue(any("HW_MCU_MISSING_PERIPH" in x for x in self._audit_code(code_dac)))

    def test_learning_board_allows_pb5_but_still_blocks_swd_and_dac(self):
        profile = load_board_profile("board_profiles/learning_board_c8t6.json", root=ROOT)
        code_ok = "void f(void) { GPIO_InitTypeDef g; RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE); GPIO_Init(GPIOB, &g); GPIO_SetBits(GPIOB, GPIO_Pin_5); }\n"
        self.assertFalse(any("HW_OLED_BLOCKED_PIN" in x for x in self._audit_code(code_ok, profile)))

        code_swd = "void f(void) { GPIO_SetBits(GPIOA, GPIO_Pin_13); }\n"
        self.assertTrue(any("HW_FORBIDDEN_SWD_JTAG_PIN" in x for x in self._audit_code(code_swd, profile)))

        code_dac = "void f(void) { DAC_Init(DAC_Channel_1, 0); }\n"
        self.assertTrue(any("HW_MCU_MISSING_PERIPH" in x for x in self._audit_code(code_dac, profile)))

    def test_rc_hd_allows_dac_and_tim6_but_blocks_boot1(self):
        profile = load_board_profile("board_profiles/stm32f103rc_hd.json", root=ROOT)
        code_dac = "void f(void) { DAC_Init(DAC_Channel_1, 0); TIM_TimeBaseInit(TIM6, 0); }\n"
        self.assertFalse(any("HW_MCU_MISSING_PERIPH" in x for x in self._audit_code(code_dac, profile)))

        code_boot1 = "void f(void) { GPIO_SetBits(GPIOB, GPIO_Pin_2); }\n"
        self.assertTrue(any("HW_FORBIDDEN_BOOT1_PIN" in x for x in self._audit_code(code_boot1, profile)))

    def test_env_override_profile(self):
        with patch.dict(os.environ, {"STM32_BOARD_PROFILE": "board_profiles/stm32f103rc_hd.json"}):
            p = load_board_profile(root=ROOT)
            self.assertTrue(p["has_onchip_dac"])
            self.assertFalse(p["oled_blocks_pb5_pb7"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
