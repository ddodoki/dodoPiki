# services/placement_codec.py

from __future__ import annotations

import traceback
from typing import Any, Dict, List

from domain.entities import OverlayKind, OverlayPlacement, OverlayRect


# ========================================
# Placement 직렬화/역직렬화
# ========================================

def placements_to_list(placements: List[OverlayPlacement]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in placements:
        out.append(
            {
                "overlay_id": p.overlay_id,
                "kind": p.kind.value,
                "x": int(p.rect.x),
                "y": int(p.rect.y),
                "w": int(p.rect.w),
                "h": int(p.rect.h),
                "source_index": p.source_index,
            }
        )
    return out


def placements_from_list(data: Any) -> List[OverlayPlacement]:
    if not isinstance(data, list):
        return []
    out: List[OverlayPlacement] = []
    for r in data:
        if not isinstance(r, dict):
            continue
        try:
            kind = OverlayKind(str(r.get("kind")))
            out.append(
                OverlayPlacement(
                    overlay_id=str(r.get("overlay_id")),
                    kind=kind,
                    rect=OverlayRect(
                        x=int(r.get("x", 0)),
                        y=int(r.get("y", 0)),
                        w=int(r.get("w", 1)),
                        h=int(r.get("h", 1)),
                    ),
                    source_index=r.get("source_index", None),
                )
            )
        except Exception:
            err = traceback.format_exc()
            print(err)  # 콘솔에도 남김

            continue
    return out
