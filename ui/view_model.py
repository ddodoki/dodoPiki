from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, Signal

from domain.entities import OverlayPlacement


@dataclass
class PreviewState:
    locked: bool = False
    min_distance_px: int = 0


class AppViewModel(QObject):
    preview_image_ready = Signal(object)  # PIL Image
    error_occurred = Signal(str)


    def __init__(self, *, font_bytes_map: Dict[str, bytes]) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._preview_seq = 0

        self.font_bytes_map = font_bytes_map

        self.preview_state = PreviewState()
        self._placements: List[OverlayPlacement] = []

        self.input_paths: List[str] = []
        self.wm_paths: List[str] = []
        self.active_wm_path: Optional[str] = None


    def next_preview_seq(self) -> int:
        with self._lock:
            self._preview_seq += 1
            return int(self._preview_seq)


    def is_latest_seq(self, seq: int) -> bool:
        with self._lock:
            return int(seq) == int(self._preview_seq)


    def set_locked(self, locked: bool) -> None:
        with self._lock:
            self.preview_state.locked = bool(locked)


    def set_min_distance_px(self, value: int) -> None:
        with self._lock:
            self.preview_state.min_distance_px = max(0, int(value))
