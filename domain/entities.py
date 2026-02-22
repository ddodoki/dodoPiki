# domian/entities.py

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple


# ========================================
# 1. 열거형
# ========================================

class OverlayKind(str, Enum):
    IMAGE_WATERMARK = "image_watermark"
    TEXT_WATERMARK = "text_watermark"


# ========================================
# 2. 데이터 클래스
# ========================================

@dataclass(frozen=True)
class Rgb:
    r: int
    g: int
    b: int

    def to_rgba(self, a: int = 255) -> tuple[int, int, int, int]:
        return int(self.r), int(self.g), int(self.b), int(a)


@dataclass(frozen=True)
class OverlayRect:
    x: int
    y: int
    w: int
    h: int

    def to_xyxy(self) -> Tuple[int, int, int, int]:
        return self.x, self.y, self.x + self.w, self.y + self.h

    def clamp_inside(self, canvas_w: int, canvas_h: int) -> "OverlayRect":
        x = max(0, min(int(self.x), max(0, int(canvas_w) - int(self.w))))
        y = max(0, min(int(self.y), max(0, int(canvas_h) - int(self.h))))
        return OverlayRect(x=x, y=y, w=int(self.w), h=int(self.h))

    def center(self) -> Tuple[float, float]:
        return self.x + self.w / 2.0, self.y + self.h / 2.0


@dataclass
class OverlayPlacement:
    overlay_id: str
    kind: OverlayKind
    rect: OverlayRect
    source_index: Optional[int] = None
