# infra/qt_settings_repo.py

from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtWidgets import QMainWindow

from domain.debug import info_print
from infra.paths import app_data_dir


class QtSettingsRepo:

    # ========================================
    # 초기화
    # ========================================    
    """Qt 윈도우 상태 저장/복원"""
    def __init__(self):
        # app_data_dir 사용 (lib/app/settings.ini)
        settings_file = app_data_dir() / "settings.ini"
        self.settings = QSettings(str(settings_file), QSettings.Format.IniFormat)
        info_print(f"Settings file: {settings_file}")


    # ========================================
    # Public API 
    # ========================================

    def save_window(self, window: QMainWindow) -> None:
        """윈도우 위치와 크기 저장"""
        self.settings.setValue("geometry", window.saveGeometry())
        self.settings.setValue("windowState", window.saveState())
        info_print("Window geometry saved")


    def load_window(self) -> Tuple[Optional[QByteArray], Optional[QByteArray]]:
        """윈도우 위치와 크기 로드"""
        geometry = self.settings.value("geometry")
        state = self.settings.value("windowState")
        return (geometry, state)


    def restore_window(self, window: QMainWindow) -> None:
        """윈도우 위치와 크기 복원"""
        geometry, state = self.load_window()
        
        if geometry:
            window.restoreGeometry(geometry)
            info_print("Window geometry restored")
        
        if state:
            window.restoreState(state)
            info_print("Window state restored")


    def get_last_dir(self) -> str:
        """마지막 사용한 디렉토리 반환"""
        value = self.settings.value("last_dir", "")
        return str(value) if value else ""
    
    
    def set_last_dir(self, path: str) -> None:
        """마지막 사용한 디렉토리 저장"""
        self.settings.setValue("last_dir", path)
        info_print(f"Last directory saved: {path}")
