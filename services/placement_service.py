# services/placement_service.py

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from domain.debug import debug_print, error_print, info_print, warning_print


@dataclass(frozen=True)
class PlacementRequest:
    canvas_w: int
    canvas_h: int
    box_w: int
    box_h: int
    count: int
    existing_xyxy: Sequence[Tuple[int, int, int, int]] = ()
    min_distance_px: int = 0
    max_tries_per_item: int = 8000


# ========================================
# Public API
# ========================================

def place_with_min_distance(req: PlacementRequest) -> List[Tuple[int, int]]:
    """
    최소 거리를 유지하며 배치
    - 배치 실패 시 빈 좌표 반환하지 않고 skip
    """
    results = []
    attempts_per_box = 100  # 시도 횟수
    max_total_attempts = 1000  # 전체 시도 제한
    total_attempts = 0
    
    for _ in range(req.count):
        placed = False
        
        for attempt in range(attempts_per_box):
            total_attempts += 1
            if total_attempts > max_total_attempts:
                warning_print(f"Placement limit reached. Placed {len(results)}/{req.count}")
                return results
            
            # 랜덤 위치 생성
            x = random.randint(0, max(0, req.canvas_w - req.box_w))
            y = random.randint(0, max(0, req.canvas_h - req.box_h))
            
            new_box = (x, y, x + req.box_w, y + req.box_h)
            
            # 기존 박스들과 충돌 체크
            collision = False
            for ex in req.existing_xyxy:
                if _boxes_overlap_with_margin(new_box, ex, req.min_distance_px):
                    collision = True
                    break
            
            if not collision:
                # 이미 배치된 결과들과도 충돌 체크
                for rx, ry in results:
                    result_box = (rx, ry, rx + req.box_w, ry + req.box_h)
                    if _boxes_overlap_with_margin(new_box, result_box, req.min_distance_px):
                        collision = True
                        break
            
            if not collision:
                results.append((x, y))
                placed = True
                break
        
        if not placed:
            warning_print(f"Failed to place item {len(results)+1}/{req.count} after {attempts_per_box} attempts")
            # 배치 실패 시 그냥 중단 (겹치는 것보다 나음)
            break
    
    debug_print(f"[DEBUG] Successfully placed {len(results)}/{req.count} items")
    return results


def _boxes_overlap_with_margin(box1, box2, margin: int) -> bool:
    """
    두 박스가 margin을 포함하여 겹치는지 체크
    box: (x1, y1, x2, y2)
    """
    x1_min, y1_min, x1_max, y1_max = box1
    x2_min, y2_min, x2_max, y2_max = box2
    
    # margin 적용
    x1_min -= margin
    y1_min -= margin
    x1_max += margin
    y1_max += margin
    
    # 겹침 체크
    if x1_max <= x2_min or x2_max <= x1_min:
        return False
    if y1_max <= y2_min or y2_max <= y1_min:
        return False
    
    return True