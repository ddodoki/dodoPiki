from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from services.batch_report import BatchReport


class BatchSummaryDialog(QDialog):
    
    """간단한 작업 완료 요약 다이얼로그"""
    
    # ========================================
    # 1. 초기화만
    # ========================================    

    def __init__(self, report: BatchReport, parent=None):
        super().__init__(parent)
        self.report = report
        self.setWindowTitle("Task Complete")
        self.setMinimumWidth(400)
        self.setMinimumHeight(200)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        
        # counts() 메서드 사용
        ok_count, skip_count, err_count = report.counts()
        
        # 아이콘 + 메시지
        msg_layout = QHBoxLayout()
        
        # 성공 아이콘 (✓)
        icon_label = QLabel("✓")
        icon_label.setStyleSheet("font-size: 48px; color: #4CAF50; font-weight: bold;")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msg_layout.addWidget(icon_label)
        
        # 요약 메시지
        summary_text = f"""<html><body style='font-size: 14px;'>
<p style='font-size: 16px; font-weight: bold; margin-bottom: 10px;'>Task completed successfully.</p>
<p>Success: <span style='color: green; font-weight: bold;'>{ok_count}</span></p>
<p>Failed: <span style='color: red; font-weight: bold;'>{err_count}</span></p>
<p>Skipped: <span style='color: gray; font-weight: bold;'>{skip_count}</span></p>
</body></html>"""
        
        summary_label = QLabel(summary_text)
        summary_label.setTextFormat(Qt.TextFormat.RichText)
        msg_layout.addWidget(summary_label)
        msg_layout.addStretch(1)
        
        layout.addLayout(msg_layout)
        layout.addStretch(1)
        
        # 버튼
        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)
        
        self.btn_details = QPushButton("View Details")
        self.btn_details.setMinimumWidth(120)
        self.btn_details.setMinimumHeight(35)
        
        self.btn_close = QPushButton("Close")
        self.btn_close.setMinimumWidth(120)
        self.btn_close.setMinimumHeight(35)
        
        btn_layout.addWidget(self.btn_details)
        btn_layout.addWidget(self.btn_close)
        
        layout.addLayout(btn_layout)
        
        # 시그널 연결
        self.btn_details.clicked.connect(self.accept)
        self.btn_close.clicked.connect(self.reject)
