# infra/font_repo.py

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional

from domain.debug import warning_print
from domain.errors import RepoError


@dataclass(frozen=True)
class FontFile:
    key: str
    path: str


class FontRepo:

    # ========================================
    # 초기화
    # ======================================== 
        
    def __init__(self, *, font_dir: str) -> None:
        self.font_dir = font_dir


    # ========================================
    # Public API
    # ========================================

    def list_fonts(self) -> List[FontFile]:
        """폰트 파일 목록 반환"""
        try:
            # 폴더가 없으면 생성하되 예외는 발생시키지 않음
            os.makedirs(self.font_dir, exist_ok=True)
            
            out: List[FontFile] = []
            
            # 폴더가 비어있어도 예외 없이 빈 리스트 반환
            if not os.path.isdir(self.font_dir):
                return out
            
            for fn in os.listdir(self.font_dir):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in (".ttf", ".otf"):
                    continue
                path = os.path.join(self.font_dir, fn)
                if os.path.isfile(path):
                    out.append(FontFile(key=fn, path=path))
            
            out.sort(key=lambda f: f.key.lower())
            return out
            
        except Exception as exc:
            raise RepoError(f"Font list failed: {exc!r}") from exc


    def load_font_bytes_map(self) -> Dict[str, bytes]:
        """폰트 바이트 맵 로드"""
        fonts = self.list_fonts()
        
        # 폰트가 없으면 빈 딕셔너리 반환
        if not fonts:
            return {}
        
        out: Dict[str, bytes] = {}
        for f in fonts:
            try:
                with open(f.path, "rb") as fp:
                    out[f.key] = fp.read()
            except Exception as exc:
                # 개별 폰트 로드 실패해도 계속 진행
                warning_print(f"Failed to load font {f.key}: {exc}")
                continue
        return out


    def pick_default_font_key(self) -> str:
        """기본 폰트 키 반환"""
        fonts = self.list_fonts()
        return fonts[0].key if fonts else ""
