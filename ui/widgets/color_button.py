# widgets/color_button.py

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QColorDialog, QPushButton

from domain.entities import Rgb


class ColorButton(QPushButton):
    color_changed = Signal(Rgb)

    # ========================================
    # 1. 초기화
    # ========================================

    def __init__(self, title: str, initial: Rgb) -> None:
        super().__init__("Pick")
        self._title = title
        self._rgb = initial
        self._apply_style()
        self.clicked.connect(self._pick)


    def _pick(self) -> None:
        init = QColor(self._rgb.r, self._rgb.g, self._rgb.b)
        
        # QColorDialog.getColor 정적 메서드 사용 (시스템 테마 자동 적용)
        # 네이티브 다이얼로그가 아닌 Qt 다이얼로그 사용하되, 부모 윈도우 팔레트 상속
        c = QColorDialog.getColor(
            init,
            self,
            self._title,
            QColorDialog.ColorDialogOption.DontUseNativeDialog  # Qt 다이얼로그 사용 (테마 적용됨)
        )
        
        if not c.isValid():
            return
        
        self.set_rgb(Rgb(c.red(), c.green(), c.blue()))


    # ========================================
    # 2. Public API 
    # ========================================

    def rgb(self) -> Rgb:
        return self._rgb


    def set_rgb(self, rgb: Rgb | tuple[int,int,int] | list[int]) -> None: 
        """Rgb 객체 또는 리스트 [r, g, b]를 받아서 설정"""
        # 리스트/튜플을 Rgb 객체로 변환
        if isinstance(rgb, (list, tuple)):
            if len(rgb) >= 3:
                self._rgb = Rgb(r=int(rgb[0]), g=int(rgb[1]), b=int(rgb[2]))
            else:
                self._rgb = Rgb(r=255, g=255, b=255)  # 기본값
        elif isinstance(rgb, Rgb):
            self._rgb = rgb
        else:
            # 기본값
            self._rgb = Rgb(r=255, g=255, b=255)
        
        self._apply_style()
        self.color_changed.emit(self._rgb)


    # ========================================
    # 3. 내부 헬퍼 
    # ========================================

    def _apply_style(self) -> None:
        r, g, b = self._rgb.r, self._rgb.g, self._rgb.b
        # 버튼 배경색만 설정하고, 텍스트는 시스템 팔레트 사용
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Button, QColor(r, g, b))
        # 텍스트 색상은 밝기에 따라 자동 조정
        brightness = (r * 299 + g * 587 + b * 114) / 1000
        text_color = QColor(0, 0, 0) if brightness > 128 else QColor(255, 255, 255)
        palette.setColor(QPalette.ColorRole.ButtonText, text_color)
        self.setPalette(palette)
        self.setAutoFillBackground(True)


