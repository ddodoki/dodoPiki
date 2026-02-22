# ui/widgets/about_panel.py

from __future__ import annotations

import os
from pathlib import Path

# === third-party ===
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QLabel,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from domain.debug import error_print, info_print
from infra.paths import get_logo_path

try:
    from infra.paths import ensure_license_in_exe_dir, exe_dir
except ImportError:
    def exe_dir() -> Path:
        return Path(os.getcwd())

    def ensure_license_in_exe_dir():
        pass


import app_meta
APP_NAME = app_meta.APP_NAME
APP_VERSION = app_meta.APP_VERSION
HOMEPAGE = app_meta.HOMEPAGE


class AboutPanel(QWidget):
    def __init__(
        self,
        *,
        app_name: str = "",
        app_version: str = "",
        homepage: str = "",
        logo_path: str = "",  # 비어있으면 자동으로 logo.png 찾기
        parent=None
    ):
        super().__init__(parent)
        
        self.app_name = app_name or APP_NAME
        self.app_version = app_version or APP_VERSION
        self.homepage = homepage or HOMEPAGE
        
        # logo_path가 비어있으면 exe_dir/logo.png 사용
        if logo_path:
            self.logo_path = logo_path
        else:
            logo_file = get_logo_path()
            self.logo_path = str(logo_file) if logo_file.exists() else ""
        
        self._build()


    def _build(self):
        root = QVBoxLayout(self)
        root.setSpacing(12)
        
        # ============ 프로그램 정보 그룹 ============
        g_info = QGroupBox("Program Information")
        gl = QGridLayout(g_info)
        
        gl.setHorizontalSpacing(6)
        gl.setVerticalSpacing(6)
        
        # 컬럼 크기 설정
        gl.setColumnStretch(0, 0)  # 로고
        gl.setColumnStretch(1, 0)  # 레이블
        gl.setColumnStretch(2, 0)  # 값
        gl.setColumnStretch(3, 1)  # 늘어나는 여백
        
        # 로고 (왼쪽, 4행에 걸쳐)
        self.lbl_logo = QLabel()
        self.lbl_logo.setFixedSize(72, 72)
        self.lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        if self.logo_path and Path(self.logo_path).exists():
            pm = QPixmap(str(self.logo_path))
            if not pm.isNull():
                self.lbl_logo.setPixmap(
                    pm.scaled(
                        72, 72,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation
                    )
                )
                info_print(f"Logo loaded: {self.logo_path}", flush=True)
            else:
                self._set_default_logo()
        else:
            self._set_default_logo()
        
        gl.addWidget(self.lbl_logo, 0, 0, 4, 1)  # 0~3행, 0열
        
        # 프로그램명
        gl.addWidget(QLabel("Program:"), 0, 1)
        gl.addWidget(QLabel(self.app_name), 0, 2)
        
        # 버전
        gl.addWidget(QLabel("Version:"), 1, 1)
        gl.addWidget(QLabel(self.app_version), 1, 2)
        
        # 홈페이지
        gl.addWidget(QLabel("Github:"), 2, 1)
        self.lbl_home = QLabel(self.homepage if self.homepage else "-")
        self.lbl_home.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.lbl_home.linkActivated.connect(QDesktopServices.openUrl)
        if self.homepage:
            self.lbl_home.setText(
                f'<a href="{self.homepage}">{self.homepage}</a>'
            )
        gl.addWidget(self.lbl_home, 2, 2)
        
        # 라이선스 폴더 열기 버튼
        self.btn_license = QPushButton("Open License Folder")
        self.btn_license.setMinimumWidth(10)
        self.btn_license.clicked.connect(self._open_license_folder)
        
        gl.addWidget(
            self.btn_license, 3, 2, 1, 1,  # 3행 2열에 배치, 1개 열만 차지
            alignment=Qt.AlignmentFlag.AlignLeft # 또는 AlignRight (취향에 따라 선택)
        )

        # 빈 컬럼 (오른쪽 여백)
        gl.addWidget(QLabel(), 0, 3)
        
        root.addWidget(g_info)
        
        # ============ 사용 방법 그룹 ============
        g_manual = QGroupBox("User Guide")
        ml = QVBoxLayout(g_manual)
        
        self.edit_manual = QPlainTextEdit()
        self.edit_manual.setReadOnly(True)
        self.edit_manual.setPlainText(self._manual_text())
        
        ml.addWidget(self.edit_manual)
        
        root.addWidget(g_manual, 1)  # stretch=1


    def _set_default_logo(self):
        """ 기본 로고 설정 (이모지)"""
        self.lbl_logo.setText("🎨")
        self.lbl_logo.setStyleSheet("font-size: 48px;")


    def _open_license_folder(self):
        """라이선스 폴더 열기"""
        try:
            # 라이선스 폴더 확인 및 생성
            ensure_license_in_exe_dir()
            
            base = exe_dir()
            lic_dir = base / "Licenses"
            
            if not lic_dir.exists():
                QMessageBox.warning(
                    self,
                    "Notice",
                    f"License folder not found:\n{lic_dir}"
                )
                return
            
            # 폴더 열기
            QDesktopServices.openUrl(lic_dir.as_uri())
        except OSError as e:
            QMessageBox.warning(
                self,
                "Error",
                f"Cannot open license folder:\n{e}"
            )


    def _manual_text(self) -> str:
        """Manual text"""
        return """

[ Basic Usage ]

1. Add Images
• Drag files/folders into the top-left "Image Drop" area
• Click the "Add images" button

2. Watermark Settings
• Image watermark: Drop watermark image → double-click to activate
• Text watermark: Enter text → adjust font/size/color
• Metadata: Write EXIF template
• Metadata logo: Drop watermark image → right-click → activate

3. Select Placement Mode
• Random: random position
• Fixed: same (fixed) position
• Manual: drag to adjust position

4. Preview & Save
• Select image → "Preview" auto/manual
• Run single: selected image only
• Run batch: process all

[ Shortcuts ]
• Delete: remove selected item
• Double-click label: reset resize to 0

[ Supported Formats ]
• Input: JPG, PNG, WEBP, BMP, GIF
• Output: JPG, PNG, WEBP

[ Tips ]
• Manual mode: drag watermark in Preview
• Lock button: auto-apply minimum spacing
• Preset: save/load frequently used settings
• History: export history as CSV
"""