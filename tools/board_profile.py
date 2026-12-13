"""多板型与硬件形态配置加载器（100% 向下兼容默认考场配置）。"""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_PROFILE = {
    "name": "njupt-breadboard-c8t6",
    "description": "STM32F103C8T6 最小系统板 + 面包板散件拼装（OLED 直插 PB8/PB9 物理遮挡 PB3~PB7）",
    "mcu_family": "STM32F103C8",
    "oled_blocks_pb5_pb7": True,
    "has_onchip_dac": False,
    "rgb_active_low": True,
}


def load_board_profile(profile_path: str | Path | None = None, root: Path | None = None) -> dict:
    """按 显式参数 -> 环境变量 STM32_BOARD_PROFILE -> 根目录 board_profile.json -> 默认值 顺序加载硬件配置。"""
    base_root = Path(root) if root is not None else ROOT
    profile = DEFAULT_PROFILE.copy()

    explicit = profile_path if profile_path is not None else os.environ.get("STM32_BOARD_PROFILE", "").strip() or None
    if explicit is not None:
        cand = Path(explicit)
        if not cand.is_absolute():
            cand = base_root / cand
        if not cand.is_file():
            raise FileNotFoundError(f"未找到指定的板型配置文件: {cand}")
        data = json.loads(cand.read_text(encoding="utf-8"))
        profile.update(data)
        return profile

    local_cfg = base_root / "board_profile.json"
    if local_cfg.is_file():
        data = json.loads(local_cfg.read_text(encoding="utf-8"))
        profile.update(data)
    return profile
