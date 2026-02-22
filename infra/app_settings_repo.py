# infra/app_settings_repo.py

from __future__ import annotations

import json
import os
from typing import Optional

from domain.debug import error_print, info_print


class AppSettingsRepo:
    

    # ========================================
    # 초기화 
    # ========================================

    """프로그램 설정 자동 저장/로드"""    
    def __init__(self, settings_path: str):
        self.settings_path = settings_path
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    

    # ========================================
    # Public API
    # ========================================

    def save_settings(self, settings: dict) -> None:
        """설정 저장"""
        try:
            with open(self.settings_path, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2, ensure_ascii=False)
            info_print(f"Settings saved to {self.settings_path}")
        except Exception as e:
            error_print(f"Failed to save settings: {e}")
    

    def load_settings(self) -> Optional[dict]:
        """설정 로드"""
        if not os.path.exists(self.settings_path):
            return None
        
        try:
            with open(self.settings_path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
            info_print(f"Settings loaded from {self.settings_path}")
            return settings
        except Exception as e:
            error_print(f"Failed to load settings: {e}")
            return None
