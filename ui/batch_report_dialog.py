from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from services.batch_report import BatchReport


class BatchReportDialog(QDialog):

    # ========================================
    # 1. 초기화/빌드
    # ========================================
    
    def __init__(self, report: BatchReport, output_dir: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batch Results")
        self.resize(1200, 560)

        self._report = report
        self._output_dir = output_dir

        ok, sk, er = report.counts()
        self.lbl = QLabel(f"Success={ok}  Skipped={sk}  Errors={er}")

        self.chk_ok = QCheckBox("Show Success Only")
        self.chk_skip = QCheckBox("Show Skipped Only")
        self.chk_err = QCheckBox("Show Errors Only")
        self.chk_ok.setChecked(True)
        self.chk_skip.setChecked(True)
        self.chk_err.setChecked(True)

        self.btn_open_outdir = QPushButton("Open Output Folder")
        self.btn_retry_failed = QPushButton("Retry Failed")
        self.btn_copy_errors = QPushButton("Copy Errors")
        self.btn_copy_all = QPushButton("Copy All Results")

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Status", "Source", "Output", "Message"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setWordWrap(False)

        top = QHBoxLayout()
        top.addWidget(self.lbl, 1)
        top.addWidget(self.chk_ok)
        top.addWidget(self.chk_skip)
        top.addWidget(self.chk_err)
        top.addSpacing(10)
        top.addWidget(self.btn_open_outdir)
        top.addWidget(self.btn_retry_failed)
        top.addWidget(self.btn_copy_errors)
        top.addWidget(self.btn_copy_all)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.buttons.rejected.connect(self.reject)

        lay = QVBoxLayout()
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.buttons)
        self.setLayout(lay)

        self._fill()
        self._wire()
        self._apply_filter()


    def _fill(self) -> None:
        for r in self._report.rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(r.status))
            self.table.setItem(row, 1, QTableWidgetItem(r.src_path))
            self.table.setItem(row, 2, QTableWidgetItem(r.out_path))
            self.table.setItem(row, 3, QTableWidgetItem(r.message))

        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)


    def _wire(self) -> None:
        self.chk_ok.toggled.connect(self._apply_filter)
        self.chk_skip.toggled.connect(self._apply_filter)
        self.chk_err.toggled.connect(self._apply_filter)

        self.btn_copy_errors.clicked.connect(self._copy_errors)
        self.btn_copy_all.clicked.connect(self._copy_all)
        self.btn_open_outdir.clicked.connect(self._open_output_dir)
        self.btn_retry_failed.clicked.connect(self._accept_retry_failed)
        self.table.cellDoubleClicked.connect(self._open_cell_path)


    def _apply_filter(self) -> None:
        show_ok = self.chk_ok.isChecked()
        show_skip = self.chk_skip.isChecked()
        show_err = self.chk_err.isChecked()

        # QTableWidget 필터는 setRowHidden으로 처리
        for i in range(self.table.rowCount()):
            status_item = self.table.item(i, 0)
            status = status_item.text() if status_item else ""
            visible = (
                (status == "OK" and show_ok) or
                (status == "SKIP" and show_skip) or
                (status == "ERR" and show_err)
            )
            self.table.setRowHidden(i, not visible)


    # ========================================
    # 2. Public API
    # ========================================

    def failed_paths(self) -> list[str]:
        paths: list[str] = []
        for r in self._report.rows:
            if r.status in ("ERR", "SKIP"):
                paths.append(r.src_path)
        return paths


    # ========================================
    # 3. 버튼 액션
    # ========================================

    def _copy_errors(self) -> None:
        lines = []
        for r in self._report.rows:
            if r.status == "ERR":
                lines.append(f"{r.src_path}\t{r.message}")
        QGuiApplication.clipboard().setText("\n".join(lines))


    def _copy_all(self) -> None:
        lines = []
        for r in self._report.rows:
            lines.append(f"{r.status}\t{r.src_path}\t{r.out_path}\t{r.message}")
        QGuiApplication.clipboard().setText("\n".join(lines))


    def _open_output_dir(self) -> None:
        p = (self._output_dir or "").strip()
        if not p:
            return
        if os.path.isdir(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))  # open local folder


    def _accept_retry_failed(self) -> None:
        self.done(2)  # custom code for "retry failed"


    def _open_cell_path(self, row: int, col: int) -> None:
        # 더블클릭: Source/Output 셀에 경로가 있으면 열기
        if col not in (1, 2):
            return
        it = self.table.item(row, col)
        if not it:
            return
        path = it.text().strip()
        if not path:
            return
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))  # file or folder
