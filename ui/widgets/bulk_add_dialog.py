# ui/widgets/bulk_add_dialog.py (순환 import 제거)

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QProgressBar,
    QVBoxLayout,
)


class BulkAddDialog(QDialog):
    """대량 파일 추가 진행률 다이얼로그"""

    canceled = Signal()  # 취소 시그널

    def __init__(self, total_files: int, parent=None):
        super().__init__(parent)
        self.total_files = total_files
        self._processed = 0
        self._cancelled = False
        
        self.setWindowTitle("Adding files...")
        self.setFixedSize(420, 140)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self._build_ui()
    
    def _build_ui(self):
        layout = QVBoxLayout(self)
        
        title = QLabel("Adding image files...")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        layout.addWidget(title)
        
        self.lbl_current = QLabel("Preparing...")
        self.lbl_current.setAlignment(Qt.AlignmentFlag.AlignCenter)
        #self.lbl_current.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(self.lbl_current)
        
        self.progress = QProgressBar()
        self.progress.setRange(0, max(1, self.total_files))
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        layout.addWidget(self.progress)
        
        self.lbl_status = QLabel("0 / 0 (0%)")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        #self.lbl_status.setStyleSheet("font-size: 11px; color: #333;")
        layout.addWidget(self.lbl_status)
        
        btn_layout = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        #self.btn_cancel.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        layout.addStretch()
    
        self.btn_cancel.clicked.connect(self._on_cancel)


    def update_progress(self, current_file: str | None, processed: int) -> None:
        """진행률 업데이트 (Signal에서 호출)"""
        self._processed = processed
        
        if current_file:
            filename = os.path.basename(current_file)
            display_name = f"{filename:.35}" if len(filename) > 35 else filename
            self.lbl_current.setText(display_name)
        else:
            self.lbl_current.setText("Done!")
        
        percent = (processed * 100) // max(self.total_files, 1)
        self.progress.setValue(processed)
        self.lbl_status.setText(f"{processed} / {self.total_files} ({percent}%)")

    def _on_cancel(self):
        self._cancelled = True
        self.canceled.emit()
        self.close()

    def was_cancelled(self) -> bool:
        return self._cancelled
    
    def closeEvent(self, event):
        """MainWindow 활성화"""
        main_window = self.window()
        if main_window is not None:
            main_window.setEnabled(True)
        event.accept()
