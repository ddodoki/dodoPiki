# ui/widgets/preset_panel.py
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

class PresetPanel(QWidget):
    """프리셋 선택 및 관리 패널"""

    preset_changed = Signal(str)  # 프리셋이 선택되었을 때 (name)
    save_clicked = Signal()  # 저장 버튼 클릭
    delete_clicked = Signal(str)  # 삭제 버튼 클릭 (name)

    # 시스템 프리셋 (삭제/덮어쓰기 불가)
    SYSTEM_PRESETS = {"Default", "Auto Save"}

    def __init__(self) -> None:
        super().__init__()

        self.cmbpreset = QComboBox()
        self.cmbpreset.setMinimumWidth(200)
        self.btnsave = QPushButton("Save Preset")
        self.btndelete = QPushButton("Delete Preset")
        self._previous_preset = ""  # 이전 프리셋 추적

        lay = QHBoxLayout()
        lay.addWidget(self.cmbpreset, 1)
        lay.addWidget(self.btnsave)
        lay.addWidget(self.btndelete)
        self.setLayout(lay)

        # 시그널 연결
        self.cmbpreset.currentTextChanged.connect(self._on_combo_changed)
        self.btnsave.clicked.connect(lambda: self.save_clicked.emit())
        self.btndelete.clicked.connect(self._on_delete_clicked)


    def _update_buttons(self) -> None:
        current = self.cmbpreset.currentText()
        is_system = current in self.SYSTEM_PRESETS
        # 저장 버튼은 항상 활성화 (새 프리셋 만들 수 있어야 함)
        self.btnsave.setEnabled(True)
        # 삭제만 시스템 프리셋일 때 막기
        self.btndelete.setEnabled(not is_system)


    def _on_combo_changed(self, text: str) -> None:
        """콤보박스 선택 변경"""
        self._update_buttons()
        if text:
            self.preset_changed.emit(text)


    def get_previous_preset(self) -> str:
        """이전 프리셋 반환"""
        return self._previous_preset


    def update_previous_preset(self, name: str) -> None:
        """이전 프리셋 업데이트"""
        self._previous_preset = name


    def _on_delete_clicked(self) -> None:
        """삭제 버튼 클릭"""
        current = self.cmbpreset.currentText()
        if current and current not in self.SYSTEM_PRESETS:
            self.delete_clicked.emit(current)


    def set_presets(self, names: list[str]) -> None:
        current = self.cmbpreset.currentText()
        self.cmbpreset.blockSignals(True)
        self.cmbpreset.clear()
        
        # 한글 표시명으로 시스템 프리셋 고정
        self.cmbpreset.addItem("Auto Save")
        self.cmbpreset.addItem("Default")
        
        # 실제 저장명은 영문으로 내부 매핑
        for name in sorted(names):
            if name not in {"Auto Save", "Default"}:
                self.cmbpreset.addItem(name)
        
        # 이전 선택 복원 (실제 이름으로)
        idx = self.cmbpreset.findText(current)
        if idx >= 0:
            self.cmbpreset.setCurrentIndex(idx)
        else:
            self.cmbpreset.setCurrentIndex(0)
        
        self.cmbpreset.blockSignals(False)
        self._update_buttons()


    def current_preset(self) -> str:
        """실제 저장명 반환 (한글 표시명 → 영문 실제명)"""
        display_name = self.cmbpreset.currentText()
        if display_name == "Auto Save":
            return "Auto Save"
        elif display_name == "Default":
            return "Default"
        return display_name  # 사용자 프리셋은 그대로


    def select_preset(self, name: str) -> bool:
        """실제 저장명으로 표시명 선택"""
        if name == "Auto Save":
            display_name = "Auto Save"
        elif name == "Default":
            display_name = "Default"
        else:
            display_name = name
        
        idx = self.cmbpreset.findText(display_name)
        if idx >= 0:
            self.cmbpreset.setCurrentIndex(idx)
            self._update_buttons()
            return True
        return False


    def _update_delete_button(self) -> None:
        """삭제 버튼 활성화 상태 업데이트"""
        current = self.cmbpreset.currentText()
        can_delete = bool(current and current not in self.SYSTEM_PRESETS)
        self.btndelete.setEnabled(can_delete)

