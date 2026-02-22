# ui/widgets/history_panel.py

from __future__ import annotations

import csv
import os
import platform
import subprocess
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QHeaderView,
    QMessageBox,
    QFileDialog,
)

from infra.history_repo import HistoryItem


class HistoryPanel(QGroupBox):
    
    clear_requested = Signal()

    def __init__(self) -> None:
        super().__init__("History")
        
        # 테이블 생성 (4개 컬럼)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Timestamp", "Filename", "Count", "Output Location"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        # 컬럼 크기 조정
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)  # 시간
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)  # 파일명
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)  # 개수
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)  # 저장 위치
        
        # 정렬 활성화
        self.table.setSortingEnabled(True)
        
        # 더블클릭 이벤트
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        
        # 버튼들
        self.btn_clear = QPushButton("Clear History")
        self.btn_clear.clicked.connect(self._on_clear_clicked)
        
        self.btn_export_csv = QPushButton("Export CSV")
        self.btn_export_csv.clicked.connect(self._on_export_csv_clicked)
        
        # 상단 버튼 레이아웃 (왼쪽 정렬)
        top_layout = QHBoxLayout()
        top_layout.addWidget(self.btn_clear)
        top_layout.addWidget(self.btn_export_csv)
        top_layout.addStretch(1)  # 오른쪽 여백
        
        # 메인 레이아웃
        layout = QVBoxLayout()
        layout.addLayout(top_layout)
        layout.addWidget(self.table)
        self.setLayout(layout)
        
        # 기록 데이터 저장 (파일 경로 추적용)
        self._items: List[HistoryItem] = []


    @staticmethod
    def _format_file_display(item: HistoryItem) -> str:
        """파일명 표시 포맷 (단일/복수)"""
        if item.first_file:
            filename = os.path.basename(item.first_file)
            if item.input_count > 1:
                return f"{filename} + {item.input_count - 1} more"
            return filename
        return f"{item.input_count} files"


    def set_items(self, items: List[HistoryItem]) -> None:
        """기록 목록 설정"""
        self._items = items

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for it in items:
            r = self.table.rowCount()
            self.table.insertRow(r)

            # 시간 — HistoryItem 자체를 UserRole에 저장 (6번 수정)
            time_item = QTableWidgetItem(it.ts)
            time_item.setData(Qt.ItemDataRole.UserRole, it)
            self.table.setItem(r, 0, time_item)

            # 파일명 — 헬퍼 사용 (5번 수정)
            file_item = QTableWidgetItem(self._format_file_display(it))
            self.table.setItem(r, 1, file_item)

            # 개수 — EditRole에 int 저장으로 숫자 정렬 (2번 수정)
            count_item = QTableWidgetItem()
            count_item.setData(Qt.ItemDataRole.EditRole, it.input_count)
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 2, count_item)

            # 저장 위치
            dir_item = QTableWidgetItem(it.output_dir)
            self.table.setItem(r, 3, dir_item)

        self.table.setSortingEnabled(True)


    def _open_path(self, path: str) -> None:
        """파일 또는 폴더를 OS 기본 앱으로 열기"""
        try:
            if platform.system() == "Windows":
                os.startfile(path)
            elif platform.system() == "Darwin":
                subprocess.run(["open", path], timeout=10)
            else:
                subprocess.run(["xdg-open", path], timeout=10)
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Cannot open:\n{e}")


    def _on_cell_double_clicked(self, row: int, col: int) -> None:
        """셀 더블클릭 이벤트"""
        # col=0 (시간)에 저장된 HistoryItem으로 직접 참조
        time_item = self.table.item(row, 0)
        if not time_item:
            return

        hist: HistoryItem = time_item.data(Qt.ItemDataRole.UserRole)
        if not hist:
            return

        # 파일명 컬럼 (col=1): 단일 파일만 실행
        if col == 1:
            if hist.input_count == 1:  # 텍스트 비교 대신 int 비교
                if hist.first_output and os.path.exists(hist.first_output):
                    self._open_path(hist.first_output)
                else:
                    QMessageBox.information(self, "Notice", "File not found.")
            else:
                QMessageBox.information(self, "Notice", "Only single files can be opened.")

        # 저장 위치 컬럼 (col=3): 폴더 열기
        elif col == 3:
            if hist.output_dir and os.path.exists(hist.output_dir):
                self._open_path(hist.output_dir)
            else:
                QMessageBox.information(self, "Notice", "Folder not found.")

    def _on_clear_clicked(self) -> None:
        """기록 삭제 확인 후 시그널 발생"""
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Delete all history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 부모에서 처리하도록 콜백 호출
             self.clear_requested.emit()


    def _on_export_csv_clicked(self) -> None:
        """ CSV 저장"""
        if not self._items:
            QMessageBox.information(self, "Notice", "No history to save.")
            return
        
        # 저장 경로 선택
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save as CSV",
            "history.csv",
            "CSV Files (*.csv);;All Files (*)"
        )
        
        if not file_path:
            return
        
        try:
            self._export_to_csv(file_path)
            QMessageBox.information(
                self, "Done", f"CSV file saved:\n{file_path}"
            )
        except Exception as e:
            QMessageBox.warning(self, "Error", f"CSV save failed:\n{e}")


    def _export_to_csv(self, file_path: str) -> None:
        """CSV 파일 생성"""
        with open(file_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(['Timestamp', 'Filename', 'Count', 'Output Location', 'Format'])

            for item in self._items:
                writer.writerow([
                    item.ts,
                    self._format_file_display(item),  # 헬퍼 사용 (5번 수정)
                    item.input_count,
                    item.output_dir,
                    item.format,
                ])