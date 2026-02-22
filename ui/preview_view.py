# ui/preview_view.py (스레드 안전 버전)

from __future__ import annotations

import os

from typing import Optional, Sequence, TYPE_CHECKING
from PIL import Image

from PySide6.QtCore import Qt, Signal, Slot, QObject, QPointF, QRectF, QThreadPool, QRunnable
from PySide6.QtGui import QPixmap, QPen, QColor, QWheelEvent, QPainter, QImage
from PySide6.QtWidgets import (
    QGraphicsView,
    QGraphicsScene,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
    QPushButton,
    QLabel,
    QCheckBox,
)
from domain.entities import OverlayPlacement, OverlayRect
from domain.config import JobConfig
from services.render_service import RenderAssets, render_for_batch
from domain.debug import debug_print

if TYPE_CHECKING:
    from PySide6.QtCore import SignalInstance


# ========================================
# 워커 시그널 (스레드 안전)
# ========================================

class WorkerSignals(QObject):
    """워커 스레드에서 메인 스레드로 결과 전달"""
    finished = Signal(object, object)  # (PIL.Image or None, error str or None)


class RenderWorker(QRunnable):
    """백그라운드 렌더링 작업 (스레드 안전)"""
    
    def __init__(self, src_path: str, cfg: JobConfig, assets: RenderAssets, 
                 placements: Sequence[OverlayPlacement]):
        super().__init__()
        self.src_path = src_path
        self.cfg = cfg
        self.assets = assets
        self.placements = placements
        self.signals = WorkerSignals()  
    
    @Slot()
    def run(self):
        """백그라운드 실행 (워커 스레드)"""
        try:
            pil_result = render_for_batch(
                src_path=self.src_path,
                cfg=self.cfg,
                assets=self.assets,
                placements=self.placements
            )
            # Signal로 메인 스레드에 전달
            self.signals.finished.emit(pil_result, None)
        except Exception as e:
            import traceback
            error_msg = f"{e}\n{traceback.format_exc()}"
            self.signals.finished.emit(None, error_msg)


class PreviewView(QWidget):
    """
    미리보기 뷰 (줌 + 비동기 렌더링)
    """

    overlay_moved = Signal(object) 
    render_completed = Signal(object) 
   
    def __init__(self) -> None:
        super().__init__()
        
        # ========== 줌 툴바 ==========
        self.btn_zoom_reset = QPushButton("Zoom reset")

        self.btn_zoom_in = QPushButton("Zoom in")
        self.btn_zoom_out = QPushButton("Zoom out")
        self.lbl_zoom = QLabel("Zoom Scale: 100%")
        
        self.chk_auto_preview = QCheckBox("Auto refresh")
        self.chk_auto_preview.setChecked(True)
        
        toolbar = QWidget()
        toolbar_lay = QHBoxLayout(toolbar)
        toolbar_lay.setContentsMargins(4, 4, 4, 4)
        toolbar_lay.addWidget(self.lbl_zoom)
        toolbar_lay.addWidget(self.btn_zoom_reset)
        toolbar_lay.addWidget(self.btn_zoom_in)
        toolbar_lay.addWidget(self.btn_zoom_out)
        toolbar_lay.addSpacing(20)
        toolbar_lay.addWidget(self.chk_auto_preview)
        toolbar_lay.addStretch(1)
        
        self.lbl_image_info = QLabel("No image selected.")
        self.lbl_image_info.setWordWrap(True)
        self.lbl_image_info.setStyleSheet("font-size: 10pt; padding: 4px;")
        
        # ========== Graphics View ==========
        self.scene = QGraphicsScene()
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.wheelEvent = self._view_wheel_event
        
        # ========== Layout ==========
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(toolbar)
        layout.addWidget(self.lbl_image_info)
        layout.addWidget(self.view)
        
        self._base_pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._overlays: list[DraggableOverlay] = []
        self._current_scale = 1.0
        self._band_offset = (0, 0)
        
        # 비동기 렌더링 상태
        self._render_pending = False
        self._last_placements: list[OverlayPlacement] = []
        
        # ========== 시그널 연결 ==========
        self.btn_zoom_reset.clicked.connect(self._on_zoom_reset)
        self.btn_zoom_in.clicked.connect(self._on_zoom_in)
        self.btn_zoom_out.clicked.connect(self._on_zoom_out)
    

    # ========================================
    # Public API
    # ========================================
    
    def clear(self) -> None:
        """미리보기 화면 초기화"""
        self.scene.clear()
        self._overlays.clear()
        self._base_pixmap_item = None
        self._current_scale = 1.0
        self.lbl_image_info.setText("선택된 이미지가 없습니다.")
        self.lbl_zoom.setText("Zoom Scale: 100%")
        self.scene.setBackgroundBrush(Qt.BrushStyle.NoBrush)
        self.view.resetTransform()
    

    def is_auto_preview_enabled(self) -> bool:
        """실시간 반영 활성화 여부"""
        return self.chk_auto_preview.isChecked()
    

    def truncate_filename(self, filename: str, max_chars: int = 60) -> str:
        """파일명 길이 제한: aaa...aaa.jpg"""
        if len(filename) <= max_chars:
            return filename
        
        name, ext = os.path.splitext(filename)
        half = (max_chars - len(ext) - 3) // 2  # ... 포함
        
        return f"{name[:half]}...{name[-half:]}{ext}"


    def set_image_info(self, src_path: str, src_w: int, src_h: int, src_size_kb: int,
                    out_name: str, out_w: int, out_h: int, 
                    orientation: Optional[int] = None) -> None:
        """이미지 정보 표시"""
        
        src_name = self.truncate_filename(os.path.basename(src_path), 35)
        out_name_short = self.truncate_filename(out_name, 35)
        
        # 회전값 문자열 (기존 코드 그대로)
        if orientation == 1:
            rot_text = "Normal"
        elif orientation == 3:
            rot_text = "180°"
        elif orientation == 6:
            rot_text = "90° CCW"
        elif orientation == 8:
            rot_text = "90° CW"
        elif orientation is None:
            rot_text = "Unknown"
        else:
            rot_text = f"Rot {orientation}"
        
        info_text = (
            f"- Source: {src_name} | {src_w}×{src_h} | {src_size_kb}KB | Rot {rot_text}\n"
            f"- Output: {out_name_short} | {out_w}×{out_h}"
        )
        self.lbl_image_info.setText(info_text)


    def set_image(self, pil_image: Image.Image) -> None:
        """PIL Image를 표시 (메인 스레드에서만 호출!)"""
        if pil_image.mode != "RGBA":
            pil_image = pil_image.convert("RGBA")
        
        data = pil_image.tobytes("raw", "RGBA")
        qimage = QImage(data, pil_image.width, pil_image.height, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(qimage)
        self.set_base_pixmap(pixmap)
    

    def set_base_pixmap(self, pixmap: QPixmap) -> None:
        """배경 이미지 설정"""
        self.scene.clear()
        self._overlays.clear()
        
        if pixmap.isNull():
            self._base_pixmap_item = None
            return
        
        self._base_pixmap_item = QGraphicsPixmapItem(pixmap)
        self._base_pixmap_item.setZValue(0)
        self.scene.addItem(self._base_pixmap_item)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        self._fit_in_view()
    

    def set_placements(self, placements: Sequence[OverlayPlacement], band_offset: tuple[int, int] = (0, 0)) -> None:
        """오버레이 배치 설정"""
        self._band_offset = band_offset
        self.set_overlays(list(placements), movable=False)
    

    def set_overlays(self, placements: list[OverlayPlacement], movable: bool = False) -> None:
        """오버레이 사각형들 표시"""
        for item in self._overlays:
            self.scene.removeItem(item)
        self._overlays.clear()
        
        for p in placements:
            overlay = DraggableOverlay(p, parent_view=self)
            overlay.set_movable(movable)
            overlay.setZValue(10)
            self.scene.addItem(overlay)
            self._overlays.append(overlay)
    

    def get_placements(self) -> list[OverlayPlacement]:
        """현재 오버레이들의 placement 반환"""
        return [ov.placement for ov in self._overlays]
    

    def set_movable(self, movable: bool) -> None:
        """모든 오버레이 드래그 가능/불가능 전환"""
        for ov in self._overlays:
            ov.set_movable(movable)
        
        if movable:
            self.view.setDragMode(QGraphicsView.DragMode.NoDrag)
        else:
            self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
    

    # ========================================
    # 비동기 렌더링 API (스레드 안전)
    # ========================================
    
    def render_async(self, src_path: str, cfg: JobConfig, assets: RenderAssets,
                     placements: Sequence[OverlayPlacement]) -> None:
        """비동기 렌더링 시작 (스레드 안전)"""
        if self._render_pending:
            debug_print("[Preview] Render already pending, skipping")
            return
        
        self._render_pending = True
        self._last_placements = list(placements)
        
        # 워커 생성 및 시그널 연결
        worker = RenderWorker(src_path, cfg, assets, placements)
        worker.signals.finished.connect(self._on_render_complete) 
        
        QThreadPool.globalInstance().start(worker)
        debug_print(f"[Preview] Async render started for {src_path}")
    

    @Slot(object, object)
    def _on_render_complete(self, pil_result: Optional[Image.Image], error: Optional[str]) -> None:
        """렌더링 완료 콜백"""
        self._render_pending = False
        
        if error:
            debug_print(f"[Preview] Render error: {error}")
            return
        
        if pil_result:
            self.set_image(pil_result)
            self.render_completed.emit(pil_result) 
            debug_print("[Preview] Render complete")

    
    # ========================================
    # 줌 제어
    # ========================================
    
    def _fit_in_view(self) -> None:
        """이미지 전체가 뷰포트에 맞게 배율 자동 조정"""
        if self._base_pixmap_item is None:
            return
        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self._current_scale = self.view.transform().m11()
        self._update_zoom_label()
    

    def _on_zoom_reset(self) -> None:
        self._fit_in_view()
    

    def _on_zoom_in(self) -> None:
        self._apply_zoom(1.2)
    

    def _on_zoom_out(self) -> None:
        self._apply_zoom(1.0 / 1.2)
    

    def _apply_zoom(self, factor: float) -> None:
        new_scale = self._current_scale * factor
        new_scale = max(0.1, min(5.0, new_scale))
        self.view.resetTransform()
        self.view.scale(new_scale, new_scale)
        self._current_scale = new_scale
        self._update_zoom_label()
    

    def _update_zoom_label(self) -> None:
        pct = int(self._current_scale * 100)
        self.lbl_zoom.setText(f"Zoom Scale: {pct}%")
    

    def _view_wheel_event(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self._apply_zoom(1.1)
            else:
                self._apply_zoom(1.0 / 1.1)
            event.accept()
        else:
            QGraphicsView.wheelEvent(self.view, event)


# ========================================
# DraggableOverlay
# ========================================

class DraggableOverlay(QGraphicsRectItem):
    """드래그 가능한 오버레이 사각형"""
    
    def __init__(self, placement: OverlayPlacement, parent_view: Optional[PreviewView] = None, parent=None):
        rect = placement.rect
        super().__init__(QRectF(0, 0, rect.w, rect.h), parent)
        
        self.placement = placement
        self._movable = False
        self._parent_view = parent_view
        
        self.setPos(rect.x, rect.y)
        
        pen = QPen(QColor(0, 120, 255, 180), 2)
        self.setPen(pen)
        self.setBrush(QColor(0, 120, 255, 40))
        
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable, False)
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, True)
    

    def set_movable(self, movable: bool) -> None:
        self._movable = movable
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable, movable)
        self.setCursor(Qt.CursorShape.OpenHandCursor if movable else Qt.CursorShape.ArrowCursor)
    
    
    def mouseReleaseEvent(self, event) -> None:
        """드래그 종료 시"""
        super().mouseReleaseEvent(event)
        
        if not self._movable:
            return
        
        # 현재 위치로 placement 업데이트
        pos = self.pos()
        updated_placement = OverlayPlacement(
            overlay_id=self.placement.overlay_id, 
            kind=self.placement.kind,
            rect=OverlayRect(
                x=int(pos.x()),
                y=int(pos.y()),
                w=self.placement.rect.w,
                h=self.placement.rect.h,
            ),
            source_index=self.placement.source_index,
        )
        
        # placement 업데이트
        self.placement = updated_placement
        
        # 시그널 방출
        if self._parent_view is not None:
            try:
                self._parent_view.overlay_moved.emit(updated_placement)
                debug_print(f"[DraggableOverlay] Emitted moved signal: {updated_placement.overlay_id}")
            except Exception as e:
                debug_print(f"[DraggableOverlay] Signal emit failed: {e}")
