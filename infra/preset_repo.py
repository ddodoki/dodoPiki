# infra/preset_repo.py

from __future__ import annotations

import json
import os
from typing import Any, Dict, List

from domain.debug import info_print
from domain.errors import RepoError
from domain.preset import Preset, preset_from_dict
from infra.paths import app_data_dir

class PresetRepo:

    # ========================================
    # 초기화
    # ========================================

    def __init__(self, *, preset_dir: str) -> None:

        if preset_dir:
            self._preset_dir = preset_dir
        else:
            self._preset_dir = str(app_data_dir() / "presets")
        
        os.makedirs(self._preset_dir, exist_ok=True)
        info_print(f"Preset directory: {self._preset_dir}", flush=True)

        self._preset_dir = preset_dir


    # ========================================
    # Public API 
    # ========================================

    def list_presets(self) -> List[str]:
        try:
            out: List[str] = []
            for fn in os.listdir(self._preset_dir):
                if fn.lower().endswith(".json"):
                    out.append(os.path.splitext(fn)[0])
            out.sort(key=lambda s: s.lower())
            return out
        except Exception as exc:
            raise RepoError(f"Preset list failed: {exc!r}") from exc


    def load(self, name: str) -> Preset:
        path = os.path.join(self._preset_dir, f"{name}.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                data = {}
            return preset_from_dict(name, data)
        except Exception as exc:
            raise RepoError(f"Preset load failed: {exc!r}") from exc


    def save(self, preset: Preset) -> None:
        path = os.path.join(self._preset_dir, f"{preset.name}.json")
        try:
            os.makedirs(self._preset_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(preset.payload, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            raise RepoError(f"Preset save failed: {exc!r}") from exc
