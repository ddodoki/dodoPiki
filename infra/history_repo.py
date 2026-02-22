# infra/history_repo.py

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from domain.debug import info_print
from domain.errors import RepoError
from infra.paths import app_data_dir


@dataclass(frozen=True)
class HistoryItem:
    ts: str  # 작업 시간
    input_count: int  # 파일 개수
    output_dir: str  # 저장 위치
    format: str  # 포맷
    first_file: Optional[str] = None  # 첫 번째 파일명 추가
    first_output: Optional[str] = None  # 첫 번째 출력 파일 경로 추가


class HistoryRepo:

    # ========================================
    # 초기화
    # ========================================    

    def __init__(self, *, path: str, max_items: int = 200) -> None:

        if path:
            self.path = path
        else:
            self.path = str(app_data_dir() / "history.json")
        
        self.max_items = max_items
        info_print(f" History file: {self.path}", flush=True)


    # ========================================
    # Public API 
    # ========================================

    def load(self) -> List[HistoryItem]:
        try:
            if not os.path.exists(self.path):
                return []
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if not isinstance(raw, list):
                    return []
                out: List[HistoryItem] = []
                for r in raw:
                    if not isinstance(r, dict):
                        continue
                    out.append(
                        HistoryItem(
                            ts=str(r.get("ts", "")),
                            input_count=int(r.get("input_count", 0)),
                            output_dir=str(r.get("output_dir", "")),
                            format=str(r.get("format", "")),
                            first_file=r.get("first_file"),  
                            first_output=r.get("first_output"),  
                        )
                    )
                return out
        except Exception as exc:
            raise RepoError(f"History load failed: {exc!r}") from exc


    def append(self, item: HistoryItem) -> None:
        try:
            items = self.load()
            items.insert(0, item)
            items = items[: self.max_items]
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "ts": i.ts,
                            "input_count": i.input_count,
                            "output_dir": i.output_dir,
                            "format": i.format,
                            "first_file": i.first_file, 
                            "first_output": i.first_output,  
                        }
                        for i in items
                    ],
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as exc:
            raise RepoError(f"History append failed: {exc!r}") from exc


    def clear(self) -> None:
        """ 모든 기록 삭제"""
        try:
            if os.path.exists(self.path):
                os.remove(self.path)
        except Exception as exc:
            raise RepoError(f"History clear failed: {exc!r}") from exc
