# domian/preset.py

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from domain.config import JobConfig


# ========================================
# Preset 관련
# ========================================

@dataclass(frozen=True)
class Preset:
    name: str
    payload: Dict[str, Any]


def preset_from_dict(name: str, data: Dict[str, Any]) -> Preset:
    return Preset(name=str(name), payload=dict(data or {}))
