# ui/widgets/drop_list_widget.py

from __future__ import annotations

import os
from typing import Callable, List, Optional

from PySide6.QtCore import QThread, QTimer, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QMenu

from domain.debug import debug_print, info_print, warning_print, error_print
from infra.image_utils import get_thumbnail_bytes, is_supported_image
from ui.widgets.bulk_add_dialog import BulkAddDialog


class DropListWidget(QListWidget):

    files_dropped = Signal(list) 
    all_cleared = Signal()
    _add_item_request = Signal(str)
    _add_canceled = False
    #_bulk_thread: Optional[BulkAddThread] = None
    list_changed = Signal()  # 리스트가 변경되었을 때

    # ========================================
    # 1. 초기화
    # ========================================

    def __init__(self, *, accept_images_only: bool, parent=None) -> None:
        super().__init__(parent)
        
        self._add_canceled = False 

        if parent:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        self._accept_images_only = bool(accept_images_only)
        self._custom_actions: List[tuple[str, Callable]] = []  # (label, callback)

        self.setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DropOnly)

        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._add_item_request.connect(self._add_item_with_thumb)

        # 썸네일 리스트 스타일
        self.setIconSize(QSize(40, 40))           # 아이콘 크기
        self.setGridSize(QSize(0, 54))          # 항목 크기
        self.setWordWrap(False)                   # 줄바꿈 off
        self.setAlternatingRowColors(True)        # 줄 배경 교대
        self.setStyleSheet("""
            QListWidget::item { padding-left: 8px; }
            QListWidget::item:selected { background: #4a90e2; color: white; }
        """)

        self._add_canceled = False
        self._bulk_thread = None
        self._custom_actions = []


    def dragEnterEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md and md.hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()


    def dragMoveEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md and md.hasUrls():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()


    def dropEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if not (md and md.hasUrls()):
            event.ignore()
            return

        paths: List[str] = []
        for url in md.urls():
            p = url.toLocalFile()
            if not p:
                continue
            p = os.path.normpath(p)

            if os.path.isdir(p):
                try:
                    for fn in os.listdir(p):
                        fp = os.path.join(p, fn)
                        if os.path.isfile(fp) and (not self._accept_images_only or is_supported_image(fp)):
                            paths.append(fp)
                except Exception:
                    continue
            else:
                if os.path.isfile(p) and (not self._accept_images_only or is_supported_image(p)):
                    paths.append(p)

        if not paths:
            event.ignore()
            return

        self.files_dropped.emit(paths)
        event.acceptProposedAction()


    # ========================================
    # 2. Public API
    # ========================================

    def add_custom_action(self, label: str, callback: Callable[[QListWidgetItem], None]) -> None:
        """
        컨텍스트 메뉴에 커스텀 액션 추가
        callback: 선택된 아이템을 인자로 받는 함수
        """
        self._custom_actions.append((label, callback))

    def add_single_item(self, path: str) -> None:
        self._add_item_impl(path)

    def _add_item_impl(self, image_path: str, thumb_delay_ms: int = 80) -> None:
        display_name = self._format_filename(image_path)
        item = QListWidgetItem(display_name)
        item.setData(Qt.ItemDataRole.UserRole, image_path)
        item.setToolTip(image_path)
        item.setIcon(self._get_loading_icon())
        self.addItem(item)
        QTimer.singleShot(thumb_delay_ms, lambda: self._load_thumb_async(item))


    def load_thumbnail(self, item: QListWidgetItem) -> None:
        """썸네일 로드"""
        
        if item is None:
            return
        
        path = item.data(Qt.ItemDataRole.UserRole)
        
        try:
            thumb_bytes = get_thumbnail_bytes(path)
            if thumb_bytes:
                pixmap = QPixmap()
                pixmap.loadFromData(thumb_bytes)
                pixmap = pixmap.scaled(
                    40, 40,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                item.setIcon(QIcon(pixmap))
            else:
                item.setIcon(self._get_default_icon())
        except Exception as e:
            debug_print(f"[DEBUG load_thumbnail] Failed: {e}")
            item.setIcon(self._get_default_icon())


    def add_paths(self, paths: List[str]) -> int:
        """
        Returns: 추가 요청된 개수 (실제 완료는 list_changed 시그널로 확인)
        """
        
        if not paths:
            debug_print("[DEBUG add_paths] No paths provided")
            return 0
        
        self._add_canceled = False

        debug_print(f"[DEBUG add_paths] Called with {len(paths)} paths")
        
        # 기존 경로 추출 (중복 제거)
        existing = set()
        for i in range(self.count()):
            item = self.item(i)
            path = item.data(Qt.ItemDataRole.UserRole)
            if path:
                existing.add(path)
        
        # 중복 제거
        new_paths = [p for p in paths if p not in existing]
        
        if not new_paths:
            debug_print("[DEBUG add_paths] No new paths (all duplicates)")
            return 0
        
        debug_print(f"[ADD] {len(new_paths)} files (filtered from {len(paths)})")
        
        # 5개 미만이면 즉시 추가
        if len(new_paths) < 5:
            for p in new_paths:
                if self._add_canceled:
                    break
                self.add_single_item(p)
            
            # UI 강제 업데이트
            QApplication.processEvents()
            
            # 시그널 발송
            self.list_changed.emit()
            
            debug_print(f"[DEBUG add_paths] Added {len(new_paths)} items directly")
            return len(new_paths)
        
        # 5개 이상이면 대화상자 표시
        main_window = self.window()
        if main_window:
            main_window.setEnabled(False)
        
        dialog = BulkAddDialog(len(new_paths), self)
        dialog.show()
        dialog.canceled.connect(self.cancel_add)
        
        # 추가된 개수 추적
        added_count = [0]  # mutable container for closure
        
        def process_next(idx=0):
            if self._add_canceled or idx >= len(new_paths):
                dialog.close()
                if main_window:
                    main_window.setEnabled(True)
                
                # UI 강제 업데이트
                QApplication.processEvents()
                
                # 시그널 발송
                if added_count[0] > 0:
                    self.list_changed.emit()
                
                debug_print(f"[LIST] Add stopped at {idx}/{len(new_paths)}, added {added_count[0]} files")
                return
            
            p = new_paths[idx]
            dialog.update_progress(p, idx + 1)
            self.add_single_item(p)
            added_count[0] += 1
            
            QTimer.singleShot(30, lambda: process_next(idx + 1))
        
        process_next()
        
        # 비동기 추가이므로 예상 개수 반환
        return len(new_paths)


    def _add_item_with_thumb(self, image_path: str) -> None:
        """항목 추가 [DEBUG]"""
        debug_print(f"[DEBUG] _add_item_with_thumb: {os.path.basename(image_path)}")
        
        # 항상 메인 스레드에서 실행됨 (Signal 보장)
        display_name = self._format_filename(image_path)
        item = QListWidgetItem(display_name)
        item.setData(Qt.ItemDataRole.UserRole, image_path)
        item.setToolTip(image_path)
        item.setIcon(self._get_loading_icon())
        
        self.addItem(item)
        debug_print(f"[DEBUG] Item added (count={self.count()})")
        
        # 썸네일 로드
        QTimer.singleShot(50, lambda: self._load_thumb_async(item))


    def _load_thumb_async(self, item: QListWidgetItem) -> None:
        """비동기 썸네일 로드"""
        image_path = item.data(Qt.ItemDataRole.UserRole)
        
        try:
            thumb_bytes = get_thumbnail_bytes(image_path)
            if thumb_bytes:
                icon = self._create_thumb_icon(thumb_bytes)
                item.setIcon(icon)
            else:
                item.setIcon(self._get_default_icon())
        except Exception as e:
            debug_print(f"[LIST] Thumb load failed: {e}")
            item.setIcon(self._get_default_icon())


    def _create_thumb_icon(self, thumb_bytes: Optional[bytes]) -> QIcon:
        """썸네일 바이트 → QIcon"""
        if not thumb_bytes:
            return QIcon()
        
        pixmap = QPixmap()
        if pixmap.loadFromData(thumb_bytes):
            pixmap = pixmap.scaled(
                40, 40, 
                Qt.AspectRatioMode.KeepAspectRatio, 
                Qt.TransformationMode.SmoothTransformation
            )
            return QIcon(pixmap)
        return QIcon()


    def _get_default_icon(self) -> QIcon:
        """기본 이미지 아이콘"""
        pixmap = QPixmap(40, 40)
        pixmap.fill(QColor(80, 80, 80))  # 어두운 회색
        
        painter = QPainter(pixmap)
        painter.setPen(QColor(200, 200, 200))
        painter.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        painter.drawText(2, 16, "IMG")
        painter.end()
        
        return QIcon(pixmap)


    def _get_loading_icon(self) -> QIcon:
        """로딩 중 아이콘"""
        pixmap = QPixmap(40, 40)
        pixmap.fill(QColor(200, 200, 200))  # 연한 회색
        
        painter = QPainter(pixmap)
        painter.setPen(QColor(100, 100, 100))
        painter.setFont(QFont("Arial", 8))
        painter.drawText(4, 16, "···")
        painter.end()
        
        return QIcon(pixmap)


    def _format_filename(self, path: str) -> str:
        """(EXT) filename 형식"""
        basename = os.path.basename(path)
        name, ext = os.path.splitext(basename)
        ext_upper = ext.upper().lstrip('.')
        
        max_len = 25 
        if len(name) > max_len:
            half = (max_len - 3) // 2
            name = f"{name[:half]}...{name[-half:]}"
        
        return f"({ext_upper}) {name}{ext}"


    def remove_selected(self) -> int:
        """선택된 항목 삭제 (시그널 차단)"""
        items = self.selectedItems()
        if not items:
            return 0
        
        # 삭제 중 시그널 차단
        was_blocked = self.signalsBlocked()
        self.blockSignals(True)
        
        rows = sorted([self.row(it) for it in items], reverse=True)
        for r in rows:
            self.takeItem(r)
        
        # 원래 상태로 복원
        self.blockSignals(was_blocked)
        
        # 리스트가 완전히 비었으면 all_cleared 시그널
        if self.count() == 0:
            self.all_cleared.emit()
        # 삭제 완료 후 선택 변경 알림 (한 번만)
        # elif not was_blocked:
        #     self.itemSelectionChanged.emit()
        
        self.list_changed.emit()

        return len(rows)
    

    def clear_all(self) -> None:
        """모든 아이템 제거"""
        
        debug_print(f"[DEBUG clear_all] Clearing {self.count()} items")
        
        # 취소 플래그 초기화
        self._add_canceled = False
        
        # 리스트 위젯 클리어
        self.clear()  # QListWidget.clear()
        
        # UI 강제 업데이트
        QApplication.processEvents()
        
        debug_print("[DEBUG clear_all] Widget cleared")
        
        # 시그널 발송
        self.all_cleared.emit()  # 또는 list_changed.emit()


    def dedupe(self) -> int:
        seen = set()
        removed = 0
        for i in range(self.count() - 1, -1, -1):
            path = self.item(i).data(Qt.ItemDataRole.UserRole)  # 실제 경로
            if path in seen:
                self.takeItem(i)
                removed += 1
            else:
                seen.add(path)
        return removed


    def cancel_add(self) -> None:
        """추가 즉시 중단"""
        self._add_canceled = True
        debug_print("[LIST] Add canceled!")    


    # ========================================
    # 3. 내부 헬퍼 
    # ========================================

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        
        item = self.itemAt(pos)
        
        # 커스텀 액션 추가 (아이템이 선택된 경우만)
        custom_action_objects = []
        if item and self._custom_actions:
            for label, callback in self._custom_actions:
                action = QAction(label, self)
                # 람다 대신 functools.partial 사용하거나 명시적 연결
                # 여기서는 클로저를 제대로 사용
                def make_trigger(cb, it):
                    return lambda: cb(it)
                
                action.triggered.connect(make_trigger(callback, item))
                menu.addAction(action)
                custom_action_objects.append(action)
            menu.addSeparator()
        
        # 기본 액션
        act_remove = menu.addAction("Remove Selected")
        act_clear = menu.addAction("Clear All")
        act_dedupe = menu.addAction("Remove Duplicates")

        chosen = menu.exec(self.mapToGlobal(pos))
        if chosen is None:
            return
        
        # 커스텀 액션은 이미 triggered로 실행되었으므로 여기서 처리 안 함
        if chosen in custom_action_objects:
            return
        
        # 기본 액션만 여기서 처리
        if chosen == act_remove:
            self.remove_selected()
        elif chosen == act_clear:
            self.clear_all()
        elif chosen == act_dedupe:
            self.dedupe()

