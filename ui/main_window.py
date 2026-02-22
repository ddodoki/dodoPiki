# ui/main_window.py 

from __future__ import annotations

import io
import os
import sys
import threading
import traceback
from dataclasses import replace 
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image

from PySide6.QtCore import QFileSystemWatcher, QTimer, Qt, Slot
from PySide6.QtGui import QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import app_meta
from domain.config import (
    BandSpec,
    ExifSpec,
    ImageWatermarkSpec,
    JobConfig,
    MetaOverlaySpec,
    OutputSpec,
    PreviewSpec,
    TextSpec,
)
from domain.debug import debug_print, error_print, info_print, warning_print
from domain.entities import OverlayPlacement, OverlayRect, Rgb
from infra.app_settings_repo import AppSettingsRepo
from infra.font_repo import FontRepo
from infra.history_repo import HistoryItem, HistoryRepo
from infra.image_utils import (
    apply_exif_orientation,
    get_exif_orientation,
    open_image_safe, 
    is_heic_format,   
)
from infra.paths import app_data_dir, ensure_license_in_exe_dir, exe_dir, get_icon_path
from infra.preset_repo import PresetRepo
from infra.qt_settings_repo import QtSettingsRepo
from services.batch_report import BatchReport
from services.batch_service import BatchProgress, BatchService
from services.config_mapper import cfg_to_dict
from services.placement_codec import placements_from_list, placements_to_list
from services.render_service import (
    RenderAssets,
    _load_wm_images,
    build_auto_placements,
    render_preview,
)
from ui.batch_report_dialog import BatchReportDialog
from ui.preview_view import PreviewView
from ui.widgets.about_panel import AboutPanel
from ui.widgets.drop_list_widget import DropListWidget
from ui.widgets.history_panel import HistoryPanel
from ui.widgets.options_panel import OptionsPanel
from ui.widgets.preset_panel import PresetPanel
from ui.workers import RunnableWorker, WorkerPool, WorkerResult, WorkerSignals
from domain.preset import Preset
from PySide6.QtWidgets import QApplication
import shutil
from services.render_service import _load_wm_images
from services.render_service import build_auto_placements
from domain.config import opacity_to_alpha
from services.band_render import get_band_offset
from services.render_service import _calculate_metadata_area
from datetime import datetime
from ui.batch_summary_dialog import BatchSummaryDialog
from PySide6.QtWidgets import QLineEdit, QDialogButtonBox
from domain.config import alpha_to_opacity
import json


def _pil_to_pixmap(pil_img: Image.Image) -> QPixmap:
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    qimg = QImage.fromData(buf.getvalue()) 
    return QPixmap.fromImage(qimg)


class MainWindow(QMainWindow):

    image_paths: List[str]
    lst_images: DropListWidget
    preview_view: PreviewView
    lbl_status: QLabel
    _placements: List[OverlayPlacement]
    _original_placements: Optional[List[OverlayPlacement]]


    # ========================================
    # 1. 초기화 및 설정
    # ========================================

    def __init__(self) -> None:

        super().__init__()

        # ========== Lock 초기화 (맨 위에 추가) ==========
        self._clear_lock = threading.Lock()

        # ========== 디바운스 타이머 초기화 ==========
        # 1. 옵션 변경 디바운스 타이머 (500ms)
        self._options_debounce_timer = QTimer(self)
        self._options_debounce_timer.setSingleShot(True)
        self._options_debounce_timer.setInterval(500)
        self._options_debounce_timer.timeout.connect(self._on_options_debounce_timeout)
        
        # 2. 리스트 변경 디바운스 타이머 (150ms)
        self._list_change_timer = QTimer(self)
        self._list_change_timer.setSingleShot(True)
        self._list_change_timer.setInterval(150)
        self._list_change_timer.timeout.connect(self._on_list_change_timeout)
        
        # 3. 미리보기 디바운스 타이머 (150ms)
        self._preview_debounce_timer = QTimer(self)
        self._preview_debounce_timer.setSingleShot(True)
        self._preview_debounce_timer.setInterval(150)
        self._preview_debounce_timer.timeout.connect(self._on_preview_actual)
        
        # 4. 플래그 초기화
        self._clearing_in_progress = False
        self._list_clearing = False

        self._stop_requested = False
        self._batch_stopping = False  # 중단 중 플래그 (중복 방지)

        # 즉시 초기화
        self.image_paths = []
        self._placements = []
        self._original_placements = None

        # ========== Paths ==========
        ensure_license_in_exe_dir()

        self._set_window_icon()
        self.setWindowTitle(f"{app_meta.APP_NAME} v{app_meta.APP_VERSION}")
        self.resize(1800, 450)
        
        # 데이터 저장 폴더 (lib/app)
        data_dir = app_data_dir()

        # 프로젝트 루트 (폰트 등 리소스용)
        if getattr(sys, 'frozen', False):
            # 빌드 환경: exe 폴더
            project_root = exe_dir()
        else:
            # 개발 환경: 프로젝트 루트
            project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

        # 워터마크 저장 폴더 (lib/app/watermark_img)
        self.watermark_storage_dir = str(data_dir / "watermark_img")
        os.makedirs(self.watermark_storage_dir, exist_ok=True)
        info_print(f"Watermark storage directory: {self.watermark_storage_dir}")

        # ========== Repositories ==========
        # QtSettingsRepo는 자동으로 app_data_dir/settings.ini 사용
        self._qt_settings = QtSettingsRepo()

        # 폰트는 프로젝트 루트(또는 lib) 기준
        if getattr(sys, 'frozen', False):
            # 빌드 환경: lib/font
            font_dir = str(exe_dir() / "lib" / "font")
        else:
            # 개발 환경: 프로젝트 루트/font
            font_dir = os.path.join(project_root, "font")
        self._font_repo = FontRepo(font_dir=font_dir)

        # 프리셋, 기록, 설정은 app_data_dir 사용
        self._preset_repo = PresetRepo(preset_dir=str(data_dir / "presets"))
        self._history_repo = HistoryRepo(path=str(data_dir / "history.json"))
        self._app_settings_repo = AppSettingsRepo(settings_path=str(data_dir / "app_settings.json"))

        info_print(f"Data directory: {data_dir}")
        info_print(f"Project root: {project_root}")

        # 폰트 폴더 체크 (UI 생성 전에 실행)
        self._check_font_folder()

        # ---- Services ----
        self._worker_pool = WorkerPool()
        self._batch_service = BatchService()

        # ========== State ==========
        self._stop_flag = False
        self._is_running = False
        self._placements: List[OverlayPlacement] = []
        self._placements_locked = False
        self._placement_mode = "auto"
        self._exif_custom_keep_keys: list[str] = []

        # ========== 이 부분 추가/확인 필수 ==========
        self._active_wm_path: Optional[str] = None
        self._meta_logo_path: Optional[str] = None
        self._current_resize_ratio = 1.0
        self._original_placements: Optional[List[OverlayPlacement]] = None

        # ---- Widgets ----
        # 리스트
        #self.lst_images = DropListWidget(accept_images_only=True)
        self.lst_wms = DropListWidget(accept_images_only=True)
        self.lbl_active_wm = QLabel("- Applied WM: (None)")
        self.lbl_meta_logo_file = QLabel("- Applied Logo: (None)")

        # 패널들
        self.preview_view = PreviewView()
        self.options = OptionsPanel()
        self.preset_panel = PresetPanel()
        self.history_panel = HistoryPanel()
        self.history_panel.clear_requested.connect(self._on_history_clear_requested)
        self._reload_history()

        self.about_panel = AboutPanel( 
            app_name=app_meta.APP_NAME,
            app_version=app_meta.APP_VERSION,
            homepage=app_meta.HOMEPAGE,
        )

        # 버튼들
        self.btn_add_images = QPushButton("Add Images")
        self.btn_add_wms = QPushButton("Add Watermark Images")
        self.btn_preview = QPushButton("Refresh Preview")
        self.btn_run = QPushButton("Run Batch List")
        self.btn_run_single = QPushButton("Run Single File") 
        self.btn_stop = QPushButton("Stop")
        
        # 상태 표시
        self.pbar = QProgressBar()
        self.pbar.setRange(0, 100)
        self.pbar.setValue(0)
        self.lbl_status = QLabel("Ready")
        
        # ---- 폰트 로드 ----
        self.font_bytes_map = {}
        self._load_fonts_into_options()
        
        # ---- UI 구성 ----
        self._refresh_history()
        self._build_ui()
        self._wire()
        self._install_shortcuts()

        # ========== 설정 자동 로드 ==========
        self._load_app_settings()
        
        # ========== 윈도우 설정 복원 ==========
        self._qt_settings.restore_window(self)
        
        # ========== 워터마크 이미지 자동 로드 ==========
        self._load_watermarks_from_storage()

        # ---- 파일 감시 ----
        self._watcher = QFileSystemWatcher(self)
        self._install_font_watcher()
        
        # ---- 초기 상태 복원 ----
        self._restore_window_state()
        self._apply_running_ui(False)
        self._refresh_presets()

        self._current_resize_ratio = 1.0
        self._original_placements: Optional[List[OverlayPlacement]] = None
        self._band_top_offset = 0
        self._band_bottom_offset = 0

        # PreviewView 렌더링 완료 시그널 연결
        self.preview_view.render_completed.connect(self._on_preview_render_done)

        # 추가: 밴드+Manual 모드 관련 플래그
        self._force_main_area_only = False
        self._last_band_offset_y = 0
        self._last_preview_mode = None

        # Migration: 기존 프리셋의 opacity 값 정규화
        self._migrate_preset_opacity_values()


    # ---------- UI build/wire ----------
    def _build_ui(self) -> None:

        self.lst_images = DropListWidget(accept_images_only=True, parent=self)
        self.lbl_status = QLabel("Ready", self)

        left = QVBoxLayout()
        left.addWidget(QLabel("Edit Image List (File/Folder DnD)"))
        left.addWidget(self.lst_images)
        left.addWidget(self.btn_add_images)
        left.addSpacing(10)
        
        left.addWidget(QLabel("Watermark Image List (File/Folder DnD)"))
        left.addWidget(self.lbl_active_wm)
        left.addWidget(self.lbl_meta_logo_file)
        left.addWidget(self.lst_wms)
        left.addWidget(self.btn_add_wms)

        # ---- mid: tabs (Settings / History) ----
        self.tabs = QTabWidget()

        # Settings 탭
        tab_settings = QWidget()
        tab_settings_lay = QVBoxLayout(tab_settings)
        tab_settings_lay.addWidget(self.options)
        tab_settings_lay.addWidget(self.preset_panel)
        self.tabs.addTab(tab_settings, "Options")

        # History 탭
        tab_history = QWidget()
        tab_history_lay = QVBoxLayout(tab_history)
        tab_history_lay.addWidget(self.history_panel)
        tab_history.setLayout(tab_history_lay)
        self.tabs.addTab(tab_history, "History")

        # About 탭 추가
        tab_about = QWidget()
        tab_about_lay = QVBoxLayout(tab_about)
        tab_about_lay.addWidget(self.about_panel)
        tab_about.setLayout(tab_about_lay)
        self.tabs.addTab(tab_about, "About")

        mid = QVBoxLayout()
        mid.addWidget(self.tabs)

        # 버튼 레이아웃
        btns = QHBoxLayout()
        btns.addWidget(self.btn_run_single) 
        btns.addWidget(self.btn_run)
        btns.addWidget(self.btn_stop)
        mid.addLayout(btns)

        # ---------- 오른쪽: 미리보기 ----------
        right = QVBoxLayout()
        right.addWidget(self.preview_view)  # preview_view 사용

        # 미리보기 버튼을 하단에 추가
        self.btn_preview.setMinimumHeight(50)  # 높이만 고정
        self.btn_preview.setSizePolicy(
            QSizePolicy.Policy.Expanding,  # 수평: 늘어남
            QSizePolicy.Policy.Fixed        # 수직: 고정
        )

        preview_btn_layout = QHBoxLayout()
        preview_btn_layout.addWidget(self.btn_preview)
        right.addLayout(preview_btn_layout)

        right.addWidget(self.pbar)
        right.addWidget(self.lbl_status)

        # ===== 왼쪽, 중앙 컨테이너를 고정 너비로 설정 =====
        left_container = QWidget()
        left_container.setLayout(left)
        left_container.setMaximumWidth(330)  # 왼쪽 패널 최대 너비 고정
        left_container.setMinimumWidth(330)  # 최소 너비 설정

        mid_container = QWidget()
        mid_container.setLayout(mid)
        mid_container.setMaximumWidth(550)   # 중앙 패널 최대 너비 고정
        mid_container.setMinimumWidth(550)   # 최소 너비 설정

        root = QHBoxLayout()
        root.addWidget(left_container)  # stretch 0 (기본값)
        root.addWidget(mid_container)   # stretch 0 (기본값)
        root.addLayout(right, 1)        # stretch 1 (늘어남)

        w = QWidget()
        w.setLayout(root)
        self.setCentralWidget(w)


    def _wire(self) -> None:

        # ========== 버튼 ==========
        self.btn_add_images.clicked.connect(self._on_add_images)
        self.btn_add_wms.clicked.connect(self._on_add_wms)
        self.btn_preview.clicked.connect(self._on_preview)
        self.btn_run_single.clicked.connect(self._on_run_single)
        self.btn_run.clicked.connect(self._on_run_batch)
        self.btn_stop.clicked.connect(self._on_stop)

        # ========== lst_images (DropListWidget) ==========
        self.lst_images.files_dropped.connect(self._on_images_dropped)
        self.lst_images.itemSelectionChanged.connect(self._on_preview) 
        self.lst_images.all_cleared.connect(self._on_list_cleared)
        self.lst_images.model().rowsRemoved.connect(self._on_list_changed_debounce)
        self.lst_images.model().rowsInserted.connect(self._on_list_changed_debounce)

        # 이미지 리스트 시그널 연결
        self.lst_images.list_changed.connect(self._on_list_changed_debounce)
        self.lst_images.all_cleared.connect(self._on_list_cleared)
        self.lst_images.currentItemChanged.connect(self._on_image_selected)
        
        # 드래그 앤 드롭 시그널 연결
        self.lst_images.files_dropped.connect(self._on_images_dropped)


        # ========== lst_wms (워터마크 리스트) ==========
        self.lst_wms.files_dropped.connect(self._on_wms_dropped)
        self.lst_wms.itemDoubleClicked.connect(self._on_wm_double_click)
        self.lst_wms.add_custom_action("Delete Backup", self._on_wm_delete_action)
        self.lst_wms.add_custom_action("Set as Active Watermark", self._on_wm_activate_action)
        self.lst_wms.add_custom_action("Set as Metadata Logo", self._on_set_meta_logo)

        # ========== 프리셋 패널 ==========
        self.preset_panel.save_clicked.connect(self._on_save_preset)
        self.preset_panel.delete_clicked.connect(self._on_delete_preset)
        self.preset_panel.preset_changed.connect(self._on_preset_changed)

        # ========== 미리보기 ==========
        self.preview_view.overlay_moved.connect(self._on_overlay_moved)

        # ========== 옵션 변경 (한 번만) ==========
        self._last_placement_mode = "random"
        self.options.changed.connect(self._on_options_changed_with_mode_check) 


    def _install_shortcuts(self) -> None:
        """단축키 설정"""
        sc_del = QShortcut(QKeySequence(Qt.Key.Key_Delete), self)

        def do_delete():
            if self._is_running:
                return
            
            fw = self.focusWidget()
            
            # list_widget 사용
            if fw == self.lst_images:
                n = self.lst_images.remove_selected()
                if n:
                    self.lbl_status.setText(f"Removed {n} image item(s)")
                    # image_paths도 업데이트
                    self._sync_image_paths_from_list()
            
            elif fw == self.lst_wms:
                n = self.lst_wms.remove_selected()
                if n:
                    self.lbl_status.setText(f"Removed {n} watermark item(s)")

        sc_del.activated.connect(do_delete)


    def _set_window_icon(self):
        """윈도우 아이콘 설정"""
        
        meipass = getattr(sys, '_MEIPASS', None)
        icon_path = None
        
        if getattr(sys, 'frozen', False):
            base_path = Path(sys.executable).parent
            
            # 1. _MEIPASS 확인
            if meipass:
                icon_path = Path(meipass) / "app" / "icon.ico"
            
            # 2. lib/app 확인
            if not icon_path or not icon_path.exists():
                icon_path = base_path / "lib" / "app" / "icon.ico"
            
            # 3. 루트 확인
            if not icon_path.exists():
                icon_path = base_path / "icon.ico"
        else:
            # 개발 환경
            base_path = Path(__file__).parent.parent
            icon_path = base_path / "icon.ico"
        
        if icon_path and icon_path.exists():
            icon = QIcon(str(icon_path))
            if not icon.isNull():
                self.setWindowIcon(icon)


    # ========================================
    # 2. 설정 저장 및 로드
    # ========================================

    def _load_app_settings(self) -> None:
        """저장된 설정 로드"""
        settings = self._app_settings_repo.load_settings()
        if not settings:
            info_print("No saved settings found, using defaults")
            return
        
        try:
            # ========== Image Watermark ==========
            if 'image_wm' in settings:
                self.options.chk_img_wm.setChecked(settings['image_wm'].get('enabled', True))
                self.options.chk_multi_wm.setChecked(settings['image_wm'].get('use_multi', False))
                self.options.spin_wm_count.setValue(settings['image_wm'].get('count', 5))
                self.options.spin_wm_opacity.setValue(settings['image_wm'].get('opacity', 100))
                self.options.spin_wm_scale.setValue(settings['image_wm'].get('scale', 100))
            
            # ========== Text Watermark ==========
            if 'text_wm' in settings:
                self.options.chk_text.setChecked(settings['text_wm'].get('enabled', True))
                self.options.chk_combine.setChecked(settings['text_wm'].get('combine', False))
                self.options.txt_text.setPlainText(settings['text_wm'].get('text', 'TEXT'))
                self.options.spin_text_size_pct.setValue(settings['text_wm'].get('size_pct', 3))
                self.options.spin_text_opacity.setValue(settings['text_wm'].get('opacity', 100))
                self.options.chk_bold.setChecked(settings['text_wm'].get('bold', False))
                self.options.chk_italic.setChecked(settings['text_wm'].get('italic', False))
                self.options.chk_underline.setChecked(settings['text_wm'].get('underline', False))
                self.options.cmb_text_align.setCurrentText(settings['text_wm'].get('align', 'Center'))
                self.options.chk_text_bg.setChecked(settings['text_wm'].get('bg_enabled', False))
                self.options.spin_text_bg_opacity.setValue(settings['text_wm'].get('bg_opacity', 80))
                self.options.spin_text_count.setValue(settings['text_wm'].get('count', 1))
                
                # 폰트
                font_name = settings['text_wm'].get('font')
                if font_name:
                    idx = self.options.cmb_font.findText(font_name)
                    if idx >= 0:
                        self.options.cmb_font.setCurrentIndex(idx)
                
                # 색상
                if 'text_color' in settings['text_wm']:
                    color = settings['text_wm']['text_color']
                    self.options.btn_text_color.set_rgb(Rgb(color[0], color[1], color[2]))
                if 'bg_color' in settings['text_wm']:
                    color = settings['text_wm']['bg_color']
                    self.options.btn_text_bg_color.set_rgb(Rgb(color[0], color[1], color[2]))
            
            # ========== Metadata Overlay ==========
            if 'metadata' in settings:
                self.options.chk_meta.setChecked(settings['metadata'].get('enabled', False))
                self.options.txt_meta_template.setPlainText(settings['metadata'].get('template', ''))
                self.options.spin_meta_size_pct.setValue(settings['metadata'].get('size_pct', 2))
                self.options.spin_meta_opacity.setValue(settings['metadata'].get('opacity', 100))
                self.options.cmb_meta_pos.setCurrentText(settings['metadata'].get('position', 'BL'))
                self.options.spin_meta_padding.setValue(settings['metadata'].get('padding', 18))
                self.options.cmb_meta_align.setCurrentText(settings['metadata'].get('align', 'Left'))
                self.options.chk_meta_bg.setChecked(settings['metadata'].get('bg_enabled', False))
                self.options.spin_meta_bg_opacity.setValue(settings['metadata'].get('bg_opacity', 80))
                self.options.chk_meta_logo.setChecked(settings['metadata'].get('logo_enabled', False))
                self.options.cmb_meta_logo_pos.setCurrentText(settings['metadata'].get('logo_pos', 'Left'))
                
                # 폰트
                font_name = settings['metadata'].get('font')
                if font_name:
                    idx = self.options.cmb_meta_font.findText(font_name)
                    if idx >= 0:
                        self.options.cmb_meta_font.setCurrentIndex(idx)
                
                # 색상
                if 'text_color' in settings['metadata']:
                    color = settings['metadata']['text_color']
                    self.options.btn_meta_color.set_rgb(Rgb(color[0], color[1], color[2]))
                if 'bg_color' in settings['metadata']:
                    color = settings['metadata']['bg_color']
                    self.options.btn_meta_bg_color.set_rgb(Rgb(color[0], color[1], color[2]))
            
            # ========== Placement Mode ==========
            if 'placement' in settings:
                mode = settings['placement'].get('mode', 'random')
                if mode == 'random':
                    self.options.radio_placement_random.setChecked(True)
                elif mode == 'fixed':
                    self.options.radio_placement_fixed.setChecked(True)
                elif mode == 'manual':
                    self.options.radio_placement_manual.setChecked(True)
                
                self.options.spin_min_dist.setValue(settings['placement'].get('min_distance', 100))
                self.options.cmb_fixed_anchor_img.setCurrentText(settings['placement'].get('anchor_img', 'MC'))
                self.options.cmb_fixed_anchor_text.setCurrentText(settings['placement'].get('anchor_text', 'MC'))
            
            # ========== Band ==========
            if 'band' in settings:
                self.options.chk_band.setChecked(settings['band'].get('enabled', False))
                position = settings['band'].get('position', 'inside')
                if position == 'inside':
                    self.options.radio_band_inside.setChecked(True)
                else:
                    self.options.radio_band_outside.setChecked(True)
                
                self.options.spin_band_size.setValue(settings['band'].get('size', 50))
                self.options.spin_band_opacity.setValue(settings['band'].get('opacity', 80))
                self.options.chk_band_top.setChecked(settings['band'].get('top', True))
                self.options.chk_band_bottom.setChecked(settings['band'].get('bottom', True))
                
                # 색상
                if 'color' in settings['band']:
                    color = settings['band']['color']
                    self.options.btn_band_color.set_rgb(Rgb(color[0], color[1], color[2]))
            
            # ========== Output ==========
            if 'output' in settings:
                self.options.cmb_format.setCurrentText(settings['output'].get('format', 'JPG'))
                self.options.spin_quality.setValue(settings['output'].get('quality', 95))
                self.options.spin_resize_width.setValue(settings['output'].get('resize_width', 0))
                self.options.chk_overwrite.setChecked(settings['output'].get('overwrite', False))
                
                location = settings['output'].get('location', 'original')
                if location == 'original':
                    self.options.radio_out_original.setChecked(True)
                else:
                    self.options.radio_out_custom.setChecked(True)
                
                custom_dir = settings['output'].get('custom_dir', '')
                if custom_dir:
                    self.options.txt_out_dir.setText(custom_dir)

            info_print("Settings loaded successfully")
            
        except Exception as e:
            error_print(f"Failed to apply settings: {e}")
            traceback.print_exc()


    # 설정 저장 메서드
    def _save_app_settings(self) -> None:
        """현재 설정 저장"""
        try:
            # 색상 헬퍼 함수
            def get_rgb(color_btn):
                c = color_btn.rgb()
                return [c.r, c.g, c.b]
            
            settings = {
                'image_wm': {
                    'enabled': self.options.chk_img_wm.isChecked(),
                    'use_multi': self.options.chk_multi_wm.isChecked(),
                    'count': self.options.spin_wm_count.value(),
                    'opacity': self.options.spin_wm_opacity.value(),
                    'scale': self.options.spin_wm_scale.value(),
                },
                'text_wm': {
                    'enabled': self.options.chk_text.isChecked(),
                    'combine': self.options.chk_combine.isChecked(),
                    'text': self.options.txt_text.toPlainText(),
                    'font': self.options.cmb_font.currentText(),
                    'size_pct': self.options.spin_text_size_pct.value(),
                    'opacity': self.options.spin_text_opacity.value(),
                    'bold': self.options.chk_bold.isChecked(),
                    'italic': self.options.chk_italic.isChecked(),
                    'underline': self.options.chk_underline.isChecked(),
                    'text_color': get_rgb(self.options.btn_text_color),
                    'align': self.options.cmb_text_align.currentText(),
                    'bg_enabled': self.options.chk_text_bg.isChecked(),
                    'bg_color': get_rgb(self.options.btn_text_bg_color),
                    'bg_opacity': self.options.spin_text_bg_opacity.value(),
                    'count': self.options.spin_text_count.value(),
                },
                'metadata': {
                    'enabled': self.options.chk_meta.isChecked(),
                    'template': self.options.txt_meta_template.toPlainText(),
                    'font': self.options.cmb_meta_font.currentText(),
                    'size_pct': self.options.spin_meta_size_pct.value(),
                    'opacity': self.options.spin_meta_opacity.value(),
                    'position': self.options.cmb_meta_pos.currentText(),
                    'padding': self.options.spin_meta_padding.value(),
                    'text_color': get_rgb(self.options.btn_meta_color),
                    'align': self.options.cmb_meta_align.currentText(),
                    'bg_enabled': self.options.chk_meta_bg.isChecked(),
                    'bg_color': get_rgb(self.options.btn_meta_bg_color),
                    'bg_opacity': self.options.spin_meta_bg_opacity.value(),
                    'logo_enabled': self.options.chk_meta_logo.isChecked(),
                    'logo_pos': self.options.cmb_meta_logo_pos.currentText(),
                },
                'placement': {
                    'mode': 'random',  # 무조건 random으로 저장
                    'min_distance': self.options.min_distance(),
                    'anchor_img': self.options.fixed_anchor_img(),
                    'anchor_text': self.options.fixed_anchor_text(),
                },
                'band': {
                    'enabled': self.options.chk_band.isChecked(),
                    'position': self.options.band_position(),
                    'size': self.options.spin_band_size.value(),
                    'opacity': self.options.spin_band_opacity.value(),
                    'color': get_rgb(self.options.btn_band_color),
                    'top': self.options.chk_band_top.isChecked(),
                    'bottom': self.options.chk_band_bottom.isChecked(),
                },
                'output': {
                    'format': self.options.cmb_format.currentText(),
                    'quality': self.options.spin_quality.value(),
                    'resize_width': self.options.spin_resize_width.value(),
                    'overwrite': self.options.chk_overwrite.isChecked(),
                    'location': self.options.output_location_mode(),
                    'custom_dir': self.options.txt_out_dir.text(),
                },
            }
            self._app_settings_repo.save_settings(settings)
            info_print("Settings saved successfully")
            
        except Exception as e:
            error_print(f"Failed to save settings: {e}")
            traceback.print_exc()


    def _restore_window_state(self) -> None:
        """윈도우 상태 복원"""
        try:
            g, s = self._qt_settings.load_window()
            if g:
                self.restoreGeometry(g)
            if s:
                self.restoreState(s)
            info_print("Window state restored")
        except Exception as e:
            warning_print(f"Failed to restore window state: {e}")


    # closeEvent 오버라이드
    def closeEvent(self, event) -> None:
        """프로그램 종료 시 정리"""
        info_print("Closing application...")
        
        # 1. Worker Pool 완전 종료
        if hasattr(self, '_worker_pool'):
            info_print("Shutting down worker pool...")
            self._stop_flag = True  # 기존 stop flag
            self._worker_pool.shutdown(timeout_ms=5000)
            info_print("Worker pool shutdown complete")
        
        # 2. 설정 저장
        try:
            current_preset = self.preset_panel.current_preset()
            if current_preset == "Auto Save":
                try:
                    cfg = self._collect_cfg()
                    cfg = replace(cfg, preview=replace(cfg.preview, placement_mode="random"))
                    payload = cfg_to_dict(cfg)
                    payload["text_wm"]["bg_opacity"] = self.options.spin_text_bg_opacity.value()  # 0-100
                    payload["meta"]["bg_opacity"] = self.options.spin_meta_bg_opacity.value()     # 0-100
                    payload["band"]["opacity"] = self.options.spin_band_opacity.value()     # 0-100                    
                    payload["placements"] = []
                    payload["exif"] = {
                        "mode": cfg.exif.mode,
                        "custom_keep_keys": list(cfg.exif.custom_keep_keys or []),
                    }
                    self._preset_repo.save(Preset(name="Auto Save", payload=payload))
                    info_print("Auto Save preset updated")
                except Exception as exc:
                    error_print(f"Failed to save Auto Save: {exc}")
            
            self._save_app_settings()
            self._qt_settings.save_window(self)
            info_print("Settings saved")
            
        except Exception as e:
            error_print(f"Error during close: {e}")
        
        # 3. 이벤트 수락
        event.accept()


    # ========================================
    # 3. 폰트 관리
    # ========================================

    def _check_font_folder(self) -> None:
        """폰트 폴더 및 파일 존재 여부 확인"""
        
        font_dir = self._font_repo.font_dir
        
        # 폴더가 없는 경우
        if not os.path.exists(font_dir):
            warning_print(f"Font folder not found: {font_dir}")
            QMessageBox.warning(
                None,  # 부모 없음 (아직 윈도우 생성 전)
                "Font folder not found",
                f"Font folder not found:\n{font_dir}\n\n"
                "Create a 'font' folder and add .ttf or .otf font files.\n"
                "The program will continue with limited functionality."
            )
            return
        
        # 폴더는 있지만 폰트 파일이 없는 경우
        try:
            fonts = self._font_repo.list_fonts()
            if not fonts:
                warning_print(f"No font files found in: {font_dir}")
                QMessageBox.warning(
                    None,
                    "Fonts not found",
                    f"Font files (.ttf, .otf) not found at:\n :\n{font_dir}\n\n"
                    "Add font files to the 'font' folder.\n"
                    "Text watermark and metadata overlay features will be disabled."
                )
        except Exception as e:
            warning_print(f"Failed to check fonts: {e}")


    def _load_fonts_into_options(self) -> None:
        """폰트를 옵션 패널에 로드"""
        
        try:
            self.font_bytes_map = self._font_repo.load_font_bytes_map()
            
            if not self.font_bytes_map:
                warning_print("No fonts loaded - font features will be disabled")
                self.options.set_font_items([])  # 빈 리스트
                
                # 폰트 관련 기능 비활성화 및 체크 해제
                self.options.chk_text.setEnabled(False)
                self.options.chk_text.setChecked(False)
                self.options.chk_meta.setEnabled(False)
                self.options.chk_meta.setChecked(False)
                
                # 상태 메시지 표시
                if hasattr(self, 'lbl_status'):
                    self.lbl_status.setText("Warning: No fonts - text features disabled")
            else:
                font_list = list(self.font_bytes_map.keys())
                self.options.set_font_items(font_list)
                
                # 기본 폰트 선택 (첫 번째 폰트)
                if font_list:
                    default_font = font_list[0]
                    self.options.cmb_font.setCurrentText(default_font)
                    self.options.cmb_meta_font.setCurrentText(default_font)
                    info_print(f"Default font set: {default_font}")
                
                info_print(f"Loaded {len(self.font_bytes_map)} fonts")
                
                # 폰트가 있으면 기능 활성화 (비활성화되어 있었을 경우)
                self.options.chk_text.setEnabled(True)
                self.options.chk_meta.setEnabled(True)
                
                # 상태 메시지 표시
                if hasattr(self, 'lbl_status'):
                    self.lbl_status.setText(f"Fonts loaded: {len(self.font_bytes_map)}")
                
        except Exception as e:
            error_print(f"Failed to load fonts: {e}")
            traceback.print_exc()
            
            self.font_bytes_map = {}
            self.options.set_font_items([])
            
            # 폰트 관련 기능 비활성화
            self.options.chk_text.setEnabled(False)
            self.options.chk_text.setChecked(False)
            self.options.chk_meta.setEnabled(False)
            self.options.chk_meta.setChecked(False)
            
            # 오류 상태 메시지
            if hasattr(self, 'lbl_status'):
                self.lbl_status.setText("Error: Failed to load fonts")


    def _install_font_watcher(self) -> None:
        font_dir = self._font_repo.font_dir
        if os.path.isdir(font_dir):
            self._watcher.addPath(font_dir)
            self._watcher.directoryChanged.connect(lambda _p: self._reload_fonts())
            self._watcher.fileChanged.connect(lambda _p: self._reload_fonts())


    def _reload_fonts(self) -> None:
        if self._is_running:
            return
        self._load_fonts_into_options()
        self.lbl_status.setText("Fonts reloaded")


    # ========================================
    # 4. 이미지 리스트 관리
    # ========================================

    @Slot()
    def _on_add_images(self) -> None:
        """파일 선택 대화상자로 이미지 추가"""
        if self._is_running:
            return
        
        # 클리어 플래그 강제 해제
        with self._clear_lock:
            if self._clearing_in_progress:
                debug_print("[DEBUG] Clearing in progress, but allowing file add")
                self._clearing_in_progress = False
                self._list_clearing = False
        
        start_dir = self._qt_settings.get_last_dir()
        paths, _ = QFileDialog.getOpenFileNames(self, "Select images", start_dir)
        
        if paths:
            debug_print(f"[DEBUG _on_add_images] Selected {len(paths)} files")
            self._qt_settings.set_last_dir(os.path.dirname(paths[0]))
            
            # 파일 추가
            added = self.lst_images.add_paths(paths)
            
            debug_print(f"[DEBUG _on_add_images] add_paths returned: {added}")
            
            # 동기화 (약간 지연)
            QTimer.singleShot(200, self._sync_and_update_after_add)
            
            if added > 0:
                self.lbl_status.setText(f"Adding {added} image(s)...")
                info_print(f"Adding {added} image(s)")


    def _sync_and_update_after_add(self) -> None:
        """파일 추가 후 동기화 및 UI 업데이트"""
        
        # 동기화
        self._sync_image_paths_from_list()
        
        # UI 강제 업데이트
        QApplication.processEvents()
        
        debug_print(f"[DEBUG _sync_and_update_after_add] Total images: {len(self.image_paths)}")
        
        # 상태 업데이트
        if len(self.image_paths) > 0:
            self.lbl_status.setText(f"{len(self.image_paths)} image(s) loaded")
            
            # 첫 번째 이미지 선택 (선택이 없으면)
            if not self.lst_images.selectedItems():
                self.lst_images.setCurrentRow(0)
        else:
            self.lbl_status.setText("No images")


    @Slot(list)
    def _on_images_dropped(self, paths: List[str]) -> None:
        """이미지 파일 드롭"""

        # HEIC 파일 분리
        heic_paths = [p for p in paths if is_heic_format(p)]
        valid_paths = [p for p in paths if not is_heic_format(p)]

        # HEIC 포함 시 경고 1회
        if heic_paths:
            names = "\n".join(os.path.basename(p) for p in heic_paths[:5])
            more = f"\n외 {len(heic_paths) - 5}개" if len(heic_paths) > 5 else ""
            QMessageBox.warning(
                self,
                "HEIC Not Supported",
                f"HEIC/HEIF files are not supported and were excluded.\n\n"
                f"{names}{more}\n\n"
                f"Please convert to JPG, PNG, or WEBP format."
            )

        if not valid_paths:
            return

        # 전체 경로로 중복 체크 (파일명 아님)
        existing_paths = set(self.image_paths)
        new_paths = []
        for p in paths:
            if p not in existing_paths:
                new_paths.append(p)
            else:
                debug_print(f"[DROP] Duplicate skipped: {os.path.basename(p)}")
        
        if not new_paths:
            self.lbl_status.setText("No new files (all duplicates)")
            return
        
        # 추가
        self.image_paths.extend(new_paths)
        added = self.lst_images.add_paths(new_paths)
        
        debug_print(f"[DROP] Added {added}/{len(new_paths)} new files, total: {len(self.image_paths)}")
        self.lbl_status.setText(f"Added {added} image(s)")


    @Slot()
    def _on_list_cleared(self) -> None:
        """리스트가 완전히 비워졌을 때 처리 (시그널 핸들러)"""
        
        # Lock으로 경쟁 조건 방지
        with self._clear_lock:
            if self._clearing_in_progress:
                debug_print("[DEBUG] Clear already in progress (blocked by lock)")
                return
            self._clearing_in_progress = True
        
        try:
            debug_print("[DEBUG] List cleared signal received - clearing preview")
            
            # 이미지 경로 초기화
            self.image_paths.clear()
            
            # 미리보기 초기화
            if self.preview_view is not None:
                self.preview_view.clear()
            
            # 상태 레이블
            if self.lbl_status is not None:
                self.lbl_status.setText("No images")
            
            # Placements 초기화
            self._placements.clear()
            self._original_placements = None
            
            # UI 강제 업데이트
            QApplication.processEvents()
        
        finally:
            # 100ms 후 플래그 해제 (단축)
            QTimer.singleShot(100, self._reset_clearing_flags_safe)


    @Slot(QListWidgetItem, QListWidgetItem)
    def _on_image_selected(self, current: QListWidgetItem, previous: QListWidgetItem) -> None:
        """이미지 선택이 변경되었을 때"""
        
        if self._is_running:
            return
        
        if current is None:
            debug_print("[DEBUG _on_image_selected] No item selected")
            return
        
        # 선택된 이미지 경로
        path = current.data(Qt.ItemDataRole.UserRole)
        
        if not path:
            debug_print("[DEBUG _on_image_selected] No path data")
            return
        
        debug_print(f"[DEBUG _on_image_selected] Selected: {os.path.basename(path)}")
        
        # 미리보기 갱신
        self._on_preview()


    def _reset_clearing_flags_safe(self) -> None:
        """클리어 플래그 해제 (Thread-safe)"""
        with self._clear_lock:
            self._clearing_in_progress = False
            self._list_clearing = False
        
        debug_print("[DEBUG] Clearing flags reset (ready for new files)")
        
        # UI 강제 업데이트
        QApplication.processEvents()


    def _on_list_changed_debounce(self) -> None:
        """리스트 변경 디바운싱 (행 추가/삭제)"""
        count = self.lst_images.count()
        
        debug_print(f"[DEBUG _on_list_changed_debounce] List count: {count}")
        
        # 리스트 비었으면 즉시 클리어
        if count == 0:
            # Lock으로 보호
            with self._clear_lock:
                if self._clearing_in_progress:
                    debug_print("[DEBUG] Clear already in progress, skipped")
                    return
                
                self._clearing_in_progress = True
                self._list_clearing = True
            
            try:
                if self.preview_view is not None:
                    self.preview_view.clear()
                
                if hasattr(self, '_placements'):
                    self._placements.clear()
                
                if self.lbl_status is not None:
                    self.lbl_status.setText("No images")
                
                debug_print("[DEBUG] Image list cleared (immediate)")
                
                # UI 강제 업데이트
                QApplication.processEvents()
            
            finally:
                # 100ms 후 플래그 해제 (단축)
                QTimer.singleShot(100, self._reset_clearing_flags_safe)
            
            return
        
        # 아이템 있으면 디바운스 타이머 시작
        self._list_change_timer.stop()
        self._list_change_timer.start()


    @Slot()
    def _on_list_change_timeout(self) -> None:
        """리스트 변경 디바운스 완료 (150ms 후)"""
        if self.lst_images.count() > 0:
            debug_print("[DEBUG] List changed, refreshing preview")
            self._on_preview()


    def _sync_image_paths_from_list(self) -> None:
        """리스트 위젯과 image_paths 동기화"""
        self.image_paths.clear()
        for i in range(self.lst_images.count()):
            item = self.lst_images.item(i)
            path = item.data(Qt.ItemDataRole.UserRole)
            if path:
                self.image_paths.append(path)


    def _selected_image(self) -> Optional[str]:
        """현재 선택된 이미지 경로 반환"""
        # 리스트가 비어있으면 None
        if not self.image_paths:
            return None
        
        items = self.lst_images.selectedItems()
        if not items:
            return None
        
        idx = self.lst_images.row(items[0])
        if 0 <= idx < len(self.image_paths):
            return self.image_paths[idx]
        
        return None


    # ========================================
    # 5. 워터마크 관리
    # ========================================

    @Slot()
    def _on_add_wms(self) -> None:
        if self._is_running:
            return
        
        start_dir = self._qt_settings.get_last_dir()
        paths, _ = QFileDialog.getOpenFileNames(self, "Select watermark images", start_dir)
        
        if paths:
            self._qt_settings.set_last_dir(os.path.dirname(paths[0]))
            
            # 워터마크 저장 폴더에 복사
            copied_paths = []
            for src_path in paths:
                try:
                    filename = os.path.basename(src_path)
                    dest_path = os.path.join(self.watermark_storage_dir, filename)
                    
                    # 중복 방지
                    base, ext = os.path.splitext(filename)
                    counter = 1
                    while os.path.exists(dest_path):
                        dest_path = os.path.join(self.watermark_storage_dir, f"{base}_{counter}{ext}")
                        counter += 1
                    
                    # 파일 복사
                    shutil.copy2(src_path, dest_path)
                    copied_paths.append(dest_path)
                    info_print(f"Watermark copied to storage: {dest_path}")
                except Exception as e:
                    error_print(f"Failed to copy watermark {src_path}: {e}")
                    copied_paths.append(src_path)
            
            self.lst_wms.add_paths(copied_paths)


    @Slot(list)
    def _on_wms_dropped(self, paths: List[str]) -> None:
        if self._is_running:
            return
        
        # 워터마크 저장 폴더에 복사
        copied_paths = []
        for src_path in paths:
            try:
                filename = os.path.basename(src_path)
                dest_path = os.path.join(self.watermark_storage_dir, filename)
                
                # 중복 방지: 파일명이 이미 존재하면 번호 추가
                base, ext = os.path.splitext(filename)
                counter = 1
                while os.path.exists(dest_path):
                    dest_path = os.path.join(self.watermark_storage_dir, f"{base}_{counter}{ext}")
                    counter += 1
                
                # 파일 복사
                shutil.copy2(src_path, dest_path)
                copied_paths.append(dest_path)
                info_print(f"Watermark copied to storage: {dest_path}")
            except Exception as e:
                error_print(f"Failed to copy watermark {src_path}: {e}")
                copied_paths.append(src_path)  # 복사 실패시 원본 경로 사용
        
        self.lst_wms.add_paths(copied_paths)
        self.lbl_status.setText(f"Watermarks added: {len(paths)}")


    def _load_watermarks_from_storage(self) -> None:
        """워터마크 저장 폴더에서 이미지 자동 로드"""
        if not os.path.exists(self.watermark_storage_dir):
            return
        
        image_extensions = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif')
        wm_files = []
        
        for filename in os.listdir(self.watermark_storage_dir):
            if filename.lower().endswith(image_extensions):
                full_path = os.path.join(self.watermark_storage_dir, filename)
                wm_files.append(full_path)
        
        if wm_files:
            wm_files.sort()  # 알파벳 순 정렬
            self.lst_wms.add_paths(wm_files)
            info_print(f"Loaded {len(wm_files)} watermark(s) from storage")
            self.lbl_status.setText(f"Loaded {len(wm_files)} watermark(s)")


    @Slot(object)
    def _on_wm_double_click(self, item) -> None:
        if self._is_running:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        self._active_wm_path = path
        
        # 파일명 생략 처리
        basename = os.path.basename(path)
        if len(basename) > 30:
            name, ext = os.path.splitext(basename)
            half = (30 - 3 - len(ext)) // 2
            display_name = f"{name[:half]}...{name[-half:]}{ext}"
        else:
            display_name = basename
        
        self.lbl_active_wm.setText(f"- Applied WM: {display_name}")
        self.lbl_active_wm.setToolTip(path)  # 전체 경로는 툴팁으로
        self._on_preview()


    def _on_wm_activate_action(self, item: QListWidgetItem) -> None:
        """워터마크 활성화 액션"""
        self._on_wm_double_click(item)


    @Slot(object)
    def _on_wm_delete_action(self, item) -> None:
        """워터마크 이미지를 저장소에서 삭제"""
        if self._is_running:
            return
        
        path = item.data(Qt.ItemDataRole.UserRole)
        
        # 저장소 경로인지 확인
        if not path.startswith(self.watermark_storage_dir):
            QMessageBox.warning(
                self,
                "Delete",
                "This watermark is not in the storage folder and cannot be deleted."
            )
            return
        
        # 확인 대화상자
        filename = os.path.basename(path)
        ans = QMessageBox.question(
            self,
            "Confirm Deletion",
            f"Delete this watermark file (backup) from storage?\n\n{filename}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if ans != QMessageBox.StandardButton.Yes:
            return
        
        try:
            # 파일 삭제
            os.remove(path)
            info_print(f"Deleted watermark from storage: {path}")
            
            # 리스트에서 제거
            row = self.lst_wms.row(item)
            self.lst_wms.takeItem(row)
            
            # active watermark였으면 초기화 (안전하게)
            if hasattr(self, 'active_wm_path') and self.active_wm_path == path:
                self.active_wm_path = None
                self.lbl_active_wm.setText("Active watermark: none")
            
            # metadata logo였으면 초기화 (안전하게)
            if hasattr(self, 'meta_logo_path') and self.meta_logo_path == path:
                self.meta_logo_path = None
                if hasattr(self, 'options'):
                    self.options.lbl_meta_logo_file.setText("Logo: none")
            
            self.lbl_status.setText(f"Deleted: {filename}")
            
        except Exception as e:
            QMessageBox.critical(
                self,
                "Error",
                f"Failed to delete watermark image:\n\n{e}"
            )
            error_print(f"Failed to delete watermark: {e}")
            traceback.print_exc()


    @Slot(object)
    def _on_set_meta_logo(self, item) -> None:
        """메타데이터 로고 설정"""
        if self._is_running:
            return
        
        path = item.data(Qt.ItemDataRole.UserRole)
        self._meta_logo_path = path
        
        # 파일명 축약
        basename = os.path.basename(path)
        if len(basename) > 30:
            name, ext = os.path.splitext(basename)
            half = (30 - 3 - len(ext)) // 2
            display_name = f"{name[:half]}...{name[-half:]}{ext}"
        else:
            display_name = basename
        
        self.lbl_meta_logo_file.setText(f"- Applied Logo: {display_name}")
        
        # 미리보기 갱신
        if self._selected_image():
            self._on_preview()


    # ========================================
    # 6. 미리보기
    # ========================================

    def _on_preview(self) -> None:
        """미리보기 생성 요청 (디바운스만)"""
        # 실행 중이거나 클리어 중이면 차단
        if self._is_running:
            return
        
        if getattr(self, '_clearing_in_progress', False):
            debug_print("[DEBUG] Preview blocked: clearing in progress")
            return
        
        if getattr(self, '_list_clearing', False):
            debug_print("[DEBUG] Preview blocked: list clearing")
            return
        
        if not self.preview_view.is_auto_preview_enabled():
            return
        
        # 디바운스: 타이머 재시작 (연속 선택 시 마지막만 실행)
        self._preview_debounce_timer.stop()
        self._preview_debounce_timer.start()


    @Slot()
    def _on_preview_actual(self) -> None:
        """미리보기 실제 생성"""
        # ========== 기본 검증 ==========
        if self._is_running or getattr(self, '_clearing_in_progress', False):
            return
        
        if not self.image_paths or not self.preview_view.is_auto_preview_enabled():
            return
        
        selected = self._selected_image()
        if not selected:
            self.preview_view.clear()
            return
        
        debug_print(f"[DEBUG] Preview START for: {os.path.basename(selected)}")
        
        # ========== 설정 수집 (맨 위로 이동!) ==========
        cfg = self._collect_cfg()
        
        # ========== 밴드 오프셋 계산 ==========
        current_band_offset_y = 0
        if cfg.band.enabled and cfg.band.position == "outside":
            band_h = int(cfg.band.size_px)
            if cfg.band.top_enabled:
                current_band_offset_y = -band_h
        
        last_band_offset_y = getattr(self, '_last_band_offset_y', 0)
        band_offset_changed = (current_band_offset_y != last_band_offset_y)
        
        # ========== 밴드 변경 시 placements 조정 ==========
        if band_offset_changed and cfg.preview.placement_mode == "manual" and self._original_placements:
            debug_print(f"[DEBUG] Band offset changed: {last_band_offset_y} -> {current_band_offset_y}")
            offset_diff = current_band_offset_y - last_band_offset_y
            adjusted_placements = []
            for p in self._original_placements:
                new_y = p.rect.y - offset_diff
                adjusted_placements.append(
                    OverlayPlacement(
                        overlay_id=p.overlay_id,
                        kind=p.kind,
                        rect=OverlayRect(x=p.rect.x, y=new_y, w=p.rect.w, h=p.rect.h),
                        source_index=p.source_index,
                    )
                )
            self._original_placements = adjusted_placements
            debug_print(f"[DEBUG] Adjusted {len(adjusted_placements)} placements by Y offset: {-offset_diff}")
        
        # ========== 모드 전환 감지 ==========
        current_mode = cfg.preview.placement_mode
        last_mode = getattr(self, '_last_preview_mode', None)
        
        force_main_area_only = False
        if (current_mode == "manual" and 
            last_mode in ("random", "fixed") and 
            cfg.band.enabled and cfg.band.position == "outside"):
            
            debug_print(f"[DEBUG] Band+Manual entry: FORCING placement regeneration")
            self._original_placements = None
            self._placements = []
            force_main_area_only = True
        else:
            force_main_area_only = getattr(self, '_force_main_area_only', False)
        
        self._last_band_offset_y = current_band_offset_y
        self._last_preview_mode = current_mode
        
        # ========== 워터마크 이미지 로드 ==========
        wm_images = []
        if cfg.image_wm.enabled:
            if cfg.image_wm.use_multi:
                if cfg.watermark_paths:
                    try:
                        wm_images = _load_wm_images(cfg.watermark_paths)
                        debug_print(f"[DEBUG] Loaded {len(wm_images)} watermark(s)")
                    except Exception:
                        import traceback
                        traceback.print_exc()
            else:
                if cfg.active_wm_path:
                    try:
                        wm_images = _load_wm_images([cfg.active_wm_path])
                        debug_print(f"[DEBUG] Loaded active watermark")
                    except Exception:
                        import traceback
                        traceback.print_exc()
        
        assets = RenderAssets(
            font_bytes_map=self.font_bytes_map,
            wm_images_rgba=wm_images
        )
              
        try:
            im, _ = open_image_safe(selected, apply_orientation=True)
        except RuntimeError as e:
            # HEIC 포함 미지원 포맷
            QMessageBox.warning(self, "Unsupported File", str(e))
            self.lbl_status.setText("⚠️ Unsupported file format")
            return
        except Exception as e:
            error_print(f"Failed to open image: {selected}: {e}")
            self.lbl_status.setText(f"Failed to open image: {os.path.basename(selected)}")
            return

        canvas_w, canvas_h = im.size
        
        # Manual + 기존 placements
        if cfg.preview.placement_mode == "manual" and self._original_placements:
            debug_print(f"[DEBUG] Manual mode: using existing {len(self._original_placements)} placements")
            new_placements = list(self._original_placements)
        
        # Manual + 현재 placements (역변환)
        elif cfg.preview.placement_mode == "manual" and self._placements:
            debug_print(f"[DEBUG] Manual mode: converting current placements")
            if self._current_resize_ratio != 1.0:
                inverse_ratio = 1.0 / self._current_resize_ratio
                new_placements = []
                for p in self._placements:
                    new_placements.append(
                        OverlayPlacement(
                            overlay_id=p.overlay_id,
                            kind=p.kind,
                            rect=OverlayRect(
                                x=int(p.rect.x * inverse_ratio),
                                y=int(p.rect.y * inverse_ratio),
                                w=int(p.rect.w * inverse_ratio),
                                h=int(p.rect.h * inverse_ratio),
                            ),
                            source_index=p.source_index,
                        )
                    )
            else:
                new_placements = list(self._placements)
        
        # 새로 생성 (src_path 제거 - 함수 시그니처 변경됨)
        else:
            try:
                new_placements = build_auto_placements(
                    canvas_size=(canvas_w, canvas_h),  # canvas_size 사용
                    cfg=cfg,
                    wm_images_rgba=assets.wm_images_rgba,
                    font_bytes_map=assets.font_bytes_map,
                    force_main_area_only=force_main_area_only  # 변수명 수정
                )
                debug_print(f"[DEBUG] Generated new placements: {len(new_placements)}")
                
                if new_placements is None:
                    new_placements = []
            except Exception as e:
                error_print(f"Failed to build placements: {e}")
                import traceback
                traceback.print_exc()
                new_placements = []
        
        # 원본 placements 저장 (렌더링 전에!)
        self._original_placements = list(new_placements)
        debug_print(f"[DEBUG] Saved {len(self._original_placements)} original placements")
        
        # ========== 비동기 렌더링 시작 ==========
        self.preview_view.render_async(selected, cfg, assets, new_placements)
        self.lbl_status.setText("Rendering preview...")


    # ========================================
    # 헬퍼 함수들 (밴드/모드/워터마크)
    # ========================================

    def _calculate_band_state(self, cfg: JobConfig) -> dict:
        """밴드 상태 계산 (단일 진입점)"""
        current_offset = 0
        if cfg.band.enabled and cfg.band.position == "outside":
            band_h = int(cfg.band.size_px)
            if cfg.band.top_enabled:
                current_offset = -band_h
        
        last_offset = getattr(self, '_last_band_offset_y', 0)
        
        return {
            'current': current_offset,
            'last': last_offset,
            'offset_changed': current_offset != last_offset,
            'offset_diff': current_offset - last_offset,
        }


    def _adjust_placements_for_band(self, offset_diff: int) -> None:
        """밴드 오프셋 변경 시 placements 조정"""
        if not self._original_placements:
            return
        
        adjusted = []
        for p in self._original_placements:
            new_y = p.rect.y - offset_diff
            adjusted.append(
                OverlayPlacement(
                    overlay_id=p.overlay_id,
                    kind=p.kind,
                    rect=OverlayRect(x=p.rect.x, y=new_y, w=p.rect.w, h=p.rect.h),
                    source_index=p.source_index,
                )
            )
        
        self._original_placements = adjusted
        debug_print(f"[DEBUG] Adjusted {len(adjusted)} placements by Y: {-offset_diff}")


    def _detect_mode_transition(self, cfg: JobConfig) -> bool:
        """모드 전환 감지 (fixed/random → manual)"""
        current_mode = cfg.preview.placement_mode
        last_mode = getattr(self, '_last_preview_mode', None)
        
        transition = (
            current_mode == "manual" and
            last_mode in ("random", "fixed") and
            cfg.band.enabled and cfg.band.position == "outside"
        )
        
        self._last_preview_mode = current_mode
        return transition


    def _load_watermark_images(self, cfg: JobConfig) -> list:
        """워터마크 이미지 로드 (통합)"""
        if not cfg.image_wm.enabled:
            return []
        
        try:
            if cfg.image_wm.use_multi and cfg.watermark_paths:
                return _load_wm_images(cfg.watermark_paths)
            elif cfg.active_wm_path:
                return _load_wm_images([cfg.active_wm_path])
        except Exception:
            import traceback
            traceback.print_exc()
        
        return []


    def _determine_placements(self, cfg: JobConfig, assets: RenderAssets, 
                            src_path: str) -> list:
        """Placements 결정 로직 (통합)"""
        # Manual + 기존 placements
        if cfg.preview.placement_mode == "manual" and self._original_placements:
            debug_print(f"[DEBUG] Using existing placements: {len(self._original_placements)}")
            return list(self._original_placements)
        
        # Manual + 현재 placements
        if cfg.preview.placement_mode == "manual" and self._placements:
            debug_print(f"[DEBUG] Using current placements")
            return self._scale_placements_inverse(self._placements)
        
        # # 새로 생성
        # im = Image.open(src_path)
        # im = apply_exif_orientation(im)
        # canvas_w, canvas_h = im.size

        try:
            im, _ = open_image_safe(src_path, auto_convert_heic=True, apply_orientation=True)
        except Exception as e:
            error_print(f"Failed to open image in determine_placements: {e}")
            return []
        canvas_w, canvas_h = im.size

        try:
            placements = build_auto_placements(
                canvas_size=(canvas_w, canvas_h),
                cfg=cfg,
                wm_images_rgba=assets.wm_images_rgba,
                font_bytes_map=assets.font_bytes_map,
                force_main_area_only=self._force_main_area_only
            )
            debug_print(f"[DEBUG] Generated new placements: {len(placements)}")
            return placements or []
        except Exception as e:
            error_print(f"Failed to build placements: {e}")
            return []


    def _scale_placements_inverse(self, placements: list) -> list:
        """리사이즈 역변환 (화면 좌표 → 원본 좌표)"""
        if self._current_resize_ratio == 1.0:
            return list(placements)
        
        inverse_ratio = 1.0 / self._current_resize_ratio
        scaled = []
        for p in placements:
            scaled.append(
                OverlayPlacement(
                    overlay_id=p.overlay_id,
                    kind=p.kind,
                    rect=OverlayRect(
                        x=int(p.rect.x * inverse_ratio),
                        y=int(p.rect.y * inverse_ratio),
                        w=int(p.rect.w * inverse_ratio),
                        h=int(p.rect.h * inverse_ratio),
                    ),
                    source_index=p.source_index,
                )
            )
        return scaled


    @Slot(object)
    def _on_preview_render_done(self, pil_result: Image.Image) -> None:
        """렌더링 완료 후 모드별 오버레이 처리"""
        
        # ========== 검증 ==========
        if getattr(self, '_clearing_in_progress', False):
            debug_print("[DEBUG] Preview display blocked: clearing")
            return
        
        if not self.image_paths:
            debug_print("[DEBUG] Preview display blocked: no images")
            return
        
        selected = self._selected_image()
        if not selected:
            debug_print("[DEBUG] Preview display blocked: no selection")
            return
        
        # ========== 설정 수집 ==========
        cfg = self._collect_cfg()
        current_mode = cfg.preview.placement_mode
        
        # ========== 이미지 정보 설정 ==========
        # try:
        #     src_img = Image.open(selected)
        #     src_w, src_h = src_img.size
        #     src_size_kb = os.path.getsize(selected) // 1024
        #     src_orientation = get_exif_orientation(src_img)  
        # except Exception as e:
        #     debug_print(f"[WARNING] Failed to read image info: {e}")
        #     src_w, src_h, src_size_kb = 0, 0, 0
        #     src_orientation = None  

        try:
            src_img, _ = open_image_safe(
                selected,
                apply_orientation=False,  # 원본 크기/orientation 태그 읽기용
            )
            src_w, src_h = src_img.size
            src_size_kb = os.path.getsize(selected) / 1024
            src_orientation = get_exif_orientation(src_img)
        except Exception as e:
            debug_print(f"WARNING: Failed to read image info: {e}")
            src_w, src_h, src_size_kb = 0, 0, 0
            src_orientation = None

        out_w, out_h = pil_result.size
        src_name = os.path.basename(selected)
        name_only, ext = os.path.splitext(src_name)
        out_name = f"{name_only}_wm{ext}"
        
        self.preview_view.set_image_info(
            src_path=selected,
            src_w=src_w,
            src_h=src_h,
            src_size_kb = os.path.getsize(selected) // 1024,
            out_name=out_name,
            out_w=out_w,
            out_h=out_h,
            orientation=src_orientation,  
        )
        
        # # ========== 리사이즈 비율 계산 ==========
        # original_img = Image.open(selected)
        # original_img = apply_exif_orientation(original_img)
        # orig_w, orig_h = original_img.size
        
        try:
            original_img, _ = open_image_safe(
                selected,
                apply_orientation=True,
            )
            orig_w, orig_h = original_img.size
        except Exception:
            orig_w, orig_h = src_w, src_h  # fallback

        # 밴드 적용 후 크기
        if cfg.band.enabled and cfg.band.position == "outside":
            band_h = int(cfg.band.size_px)
            if cfg.band.top_enabled:
                orig_h += band_h
            if cfg.band.bottom_enabled:
                orig_h += band_h
        
        # 실제 출력 크기와 비교
        if cfg.output.resize_width > 0 and cfg.output.resize_width < orig_w:
            self._current_resize_ratio = out_w / orig_w
        else:
            self._current_resize_ratio = 1.0
        
        debug_print(f"[DEBUG] Resize ratio: {self._current_resize_ratio:.3f}")
        
        # ========== 모드별 오버레이 처리 ==========
        if current_mode == "manual":
            # 자유 모드: display placements 계산
            display_placements = self._calculate_display_placements()
            debug_print(f"[DEBUG] Manual mode: calculated {len(display_placements)} display placements")
            
            if display_placements:
                self.preview_view.set_overlays(display_placements, movable=True)
                debug_print(f"[DEBUG] Manual mode: {len(display_placements)} overlays SHOWN (movable=True)")
                self.lbl_status.setText(f"Preview ({len(display_placements)} placements)")
            else:
                debug_print("[DEBUG] Manual mode: NO PLACEMENTS TO DISPLAY!")
                self.lbl_status.setText("Preview (no placements)")
        else:
            # 랜덤/고정 모드: 박스 숨김
            self.preview_view.set_overlays([], movable=False)
            debug_print(f"[DEBUG] {current_mode} mode: overlays HIDDEN")
            self.lbl_status.setText("Preview")


    def _calculate_display_placements(self) -> list[OverlayPlacement]:
        """디스플레이용 placements 계산"""
        if not self._original_placements:
            return []
        
        cfg = self._collect_cfg()
        resize_ratio = self._current_resize_ratio
        
        # 항상 렌더링과 동일한 band_offset 적용
        ui_band_offset_y = 0
        if cfg.band.enabled and cfg.band.position == "outside":
            band_h = int(cfg.band.size_px)
            if cfg.band.top_enabled:
                ui_band_offset_y = band_h  # +500 (렌더링과 동일)
        
        debug_print(f"[DEBUG] Display calc: resize={resize_ratio:.3f}, band_offset={ui_band_offset_y}")
        
        display_placements = []
        for p in self._original_placements:
            # 렌더링과 동일: y + band_offset → resize
            render_y = p.rect.y + ui_band_offset_y
            x = int(p.rect.x * resize_ratio)
            y = int(render_y * resize_ratio)
            w = int(p.rect.w * resize_ratio)
            h = int(p.rect.h * resize_ratio)
            
            display_placements.append(
                OverlayPlacement(
                    overlay_id=p.overlay_id,
                    kind=p.kind,
                    rect=OverlayRect(x=x, y=y, w=w, h=h),
                    source_index=p.source_index,
                )
            )
            debug_print(f"[DEBUG]   Display {p.overlay_id}: ({x},{y}) [render_y={render_y}]")
        
        return display_placements


    # ========================================
    # 7. 옵션 변경 처리
    # ========================================

    @Slot()
    def _on_options_changed(self) -> None:
        """옵션 변경 시: 타이머 재시작 (debounce)"""
        if self._is_running:
            return
        
        # 연속 변경 시 타이머를 계속 리셋 → 마지막 변경 후 500ms 뒤에만 실행
        self._options_debounce_timer.stop()
        self._options_debounce_timer.start()


    def _on_options_changed_with_mode_check(self) -> None:
        """옵션 변경 시 처리 (placement mode 변경 감지 포함)"""
        if self._is_running:
            return
        
        # 리스트 클리어 중이면 무시
        if getattr(self, '_list_clearing', False):
            return
        
        # ========== Placement Mode 변경 감지 ==========
        current_mode = self.options.placement_mode()
        prev_mode = getattr(self, '_last_placement_mode', 'random')
        
        if current_mode != prev_mode:
            debug_print(f"[DEBUG] Placement mode: {prev_mode} -> {current_mode}")
            
            # placements 초기화
            self._placements.clear()
            self._original_placements = None
            
            # Manual 모드 진입/탈출
            if current_mode == "manual":
                debug_print("[DEBUG] Entering Manual mode")
                self._set_movable(True)
            elif prev_mode == "manual":
                debug_print("[DEBUG] Leaving Manual mode")
                self._set_movable(False)
            
            # 마지막 모드 업데이트
            self._last_placement_mode = current_mode
            
            # 이미지 선택되어 있으면 미리보기 재생성
            if self._selected_image():
                self._on_preview()
            
            return  # 모드 변경 시 디바운스 타이머 시작하지 않음
        
        # ========== 일반 옵션 변경 (디바운스) ==========
        self._options_debounce_timer.stop()
        self._options_debounce_timer.start()


    @Slot()
    def _on_options_debounce_timeout(self) -> None:
        """디바운스 타이머 (500ms) 후 실행"""
        if not self.preview_view.is_auto_preview_enabled():
            return
        
        mode = self.options.placement_mode()
        
        # Manual 모드가 아닌 경우만 placements 초기화
        if mode != "manual":
            self._placements.clear()
            self._original_placements = None
        # Manual 모드에서는 placements 유지 (리사이즈만 적용)
        
        if self._selected_image():
            self._on_preview()


    # ========================================
    # 8. Placement 관리
    # ========================================

    @Slot(object)
    def _on_overlay_moved(self, moved_placement: OverlayPlacement) -> None:
        """오버레이 드래그 완료 시 원본 placements 업데이트"""
        
        debug_print(f"[DEBUG] Overlay moved: {moved_placement.overlay_id} to ({moved_placement.rect.x}, {moved_placement.rect.y})")
        
        if not self._original_placements:
            warning_print("No original placements to update!")
            return
        
        cfg = self._collect_cfg()
        resize_ratio = self._current_resize_ratio
        
        # Manual 모드 band_offset
        band_offset_y = 0
        if cfg.band.enabled and cfg.band.position == "outside" and cfg.band.top_enabled:
            band_offset_y = int(cfg.band.size_px)  # +500
        
        debug_print(f"[DEBUG] Inverse transform: band_offset={band_offset_y}, resize={resize_ratio:.3f}")
        
        display_x = moved_placement.rect.x
        display_y = moved_placement.rect.y
        render_y = display_y

        # 역변환: display → render → original
        if resize_ratio != 1.0:
            inverse_ratio = 1.0 / resize_ratio
            # 1. 화면 → 렌더링 좌표 (band 포함)
            render_y = display_y * inverse_ratio
            # 2. 렌더링 → 원본 좌표 (band 제거)
            original_y = int(render_y - band_offset_y) 
            original_x = int(display_x * inverse_ratio)
            original_w = int(moved_placement.rect.w * inverse_ratio)
            original_h = int(moved_placement.rect.h * inverse_ratio)
        else:
            original_y = int(display_y - band_offset_y) 
            original_x = int(display_x)
            original_w = int(moved_placement.rect.w)
            original_h = int(moved_placement.rect.h)
        
        debug_print(f"[DEBUG] Display coords: ({display_x}, {display_y})")
        debug_print(f"[DEBUG] Render Y: {render_y if 'render_y' in locals() else display_y:.1f}")
        debug_print(f"[DEBUG] Original coords: ({original_x}, {original_y})")
        
        # 업데이트
        found = False
        for i, original_p in enumerate(self._original_placements):
            if original_p.overlay_id == moved_placement.overlay_id:
                new_placement = OverlayPlacement(
                    overlay_id=original_p.overlay_id,
                    kind=original_p.kind,
                    rect=OverlayRect(x=original_x, y=original_y, w=original_w, h=original_h),
                    source_index=original_p.source_index,
                )
                self._original_placements[i] = new_placement
                found = True
                debug_print(f"[DEBUG] Updated original placement {i}: {original_p.overlay_id}")
                break
        
        if found:
            self._placements = list(self._original_placements)
            if self.preview_view.is_auto_preview_enabled():
                debug_print("[DEBUG] Triggering preview update after drag")
                self._on_preview()
            else:
                debug_print("[DEBUG] Auto-refresh disabled")
        else:
            warning_print(f"Placement {moved_placement.overlay_id} not found!")


    def _set_movable(self, movable: bool) -> None:
        """오버레이 드래그 가능/불가능 전환"""
        self.preview_view.set_movable(movable)
        self._sync_overlays_to_view()


    def _sync_overlays_to_view(self) -> None:
        """현재 placements를 PreviewView에 오버레이로 표시"""
        cfg = self._collect_cfg()
        movable = (cfg.preview.placement_mode == "manual")
        self.preview_view.set_overlays(self._placements, movable=movable)


    def _on_overlay_move_end(self, _p: OverlayPlacement) -> None:
        """드래그 종료 시: manual 모드에서만 미리보기 재렌더"""
        if self._is_running or self._placement_mode != "manual":
            return
        self._on_preview()


    def _on_move_mode(self) -> None:
        """객체 이동 모드: manual로 전환 + 드래그 활성화"""
        if self._is_running:
            return
        
        self._placement_mode = "manual"  # 사용자 지정 모드로 전환
        self.options.spin_min_dist.setEnabled(False)
        self._set_movable(True)
        self.lbl_status.setText("Manual placement mode (drag to adjust)")


    def _on_lock_mode(self) -> None:
        """객체 고정(랜덤 재배치): auto 모드로 재생성"""
        if self._is_running:
            return

        self._placement_mode = "auto"  # 랜덤 배치 모드로 전환
        self.options.spin_min_dist.setEnabled(True)
        
        src = self._selected_image()
        if not src:
            self._set_movable(False)
            return

        cfg = self._collect_cfg()

        def job(signals: WorkerSignals):
            wm_images = []
            try:
                wm_images = _load_wm_images(cfg.watermark_paths)
            except Exception:
                wm_images = []

            assets = RenderAssets(font_bytes_map=self.font_bytes_map, wm_images_rgba=wm_images)
            # im = Image.open(src)
            # w, h = im.size
            # new_pl = build_auto_placements(
            #     canvas_size=(w, h),
            #     cfg=cfg,
            #     wm_images_rgba=assets.wm_images_rgba,
            #     font_bytes_map=assets.font_bytes_map,
            # )
            # out = render_preview(src_path=src, cfg=cfg, assets=assets, placements=new_pl)
            # return new_pl, out

            try:
                im, _ = open_image_safe(src, apply_orientation=True)
            except Exception as e:
                error_print(f"Lock mode: failed to open {src}: {e}")
                raise
            w, h = im.size
            new_pl = build_auto_placements(
                canvas_size=(w, h),
                cfg=cfg,
                wm_images_rgba=assets.wm_images_rgba,
                font_bytes_map=assets.font_bytes_map,
            )
            out = render_preview(src_path=src, cfg=cfg, assets=assets, placements=new_pl)
            return new_pl, out

        worker = RunnableWorker(job)
        worker.signals.finished.connect(self._on_lock_done)
        self._worker_pool.start(worker)
        self.lbl_status.setText("Locking (regenerating placements)...")


    @Slot(object)
    def _on_lock_done(self, result) -> None:
        if not result.ok:
            QMessageBox.critical(self, "Error", result.error or "Lock failed")
            self._show_error("Error", "Lock failed", result.error or "")
            self.lbl_status.setText("Lock failed")
            return
        new_pl, pil_img = result.payload
        self._placements = list(new_pl)
        self.preview_view.set_base_pixmap(_pil_to_pixmap(pil_img))
        self._set_movable(False)
        self.lbl_status.setText("Locked (min distance applied)")


    # ========================================
    # 9. 설정 수집
    # ========================================

    def _collect_cfg(self) -> JobConfig:

        input_paths = [self.lst_images.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lst_images.count())]
        wm_paths = [self.lst_wms.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lst_wms.count())]
        
        exif_mode = str(self.options.cmb_exif.currentText()).strip()
        debug_print(f"[DEBUG CFG] EXIF mode from UI: '{exif_mode}'")
        debug_print(f"[DEBUG CFG] cmb_exif current index: {self.options.cmb_exif.currentIndex()}")
        #custom_keys = []  # 항상 빈 리스트
        
        # 수정: custom 모드일 때만 저장된 키 사용
        if exif_mode == "custom":
            custom_keys = list(self._exif_custom_keep_keys or [])
            debug_print(f"[DEBUG CFG] Custom EXIF keys: {custom_keys}")
        else:
            custom_keys = []

        # Placement mode 반영
        placement_mode = self.options.placement_mode()
        fixed_anchor_img = self.options.fixed_anchor_img()
        fixed_anchor_text = self.options.fixed_anchor_text()

        # Output directory 결정
        out_mode = self.options.output_location_mode()
        if out_mode == "original":
            if input_paths:
                first_dir = os.path.dirname(input_paths[0])
                output_dir = os.path.join(first_dir, "output")
            else:
                output_dir = None
        else:
            output_dir = self.options.txt_out_dir.text().strip() or None


        text_bg_opacity_ui = self.options.spin_text_bg_opacity.value()
        meta_bg_opacity_ui = self.options.spin_meta_bg_opacity.value()
        band_opacity_ui = self.options.spin_band_opacity.value()
        
        debug_print(f"[DEBUG _collect_cfg] UI 값 읽기:")
        debug_print(f"  text_bg_opacity UI: {text_bg_opacity_ui}%")
        debug_print(f"  meta_bg_opacity UI: {meta_bg_opacity_ui}%")
        debug_print(f"  band_opacity UI: {band_opacity_ui}%")
        
        # 변환
        text_bg_alpha = opacity_to_alpha(text_bg_opacity_ui)
        meta_bg_alpha = opacity_to_alpha(meta_bg_opacity_ui)
        band_alpha = opacity_to_alpha(band_opacity_ui)
        
        debug_print(f"[DEBUG _collect_cfg] Alpha 변환 후:")
        debug_print(f"  text_bg_opacity alpha: {text_bg_alpha}/255")
        debug_print(f"  meta_bg_opacity alpha: {meta_bg_alpha}/255")
        debug_print(f"  band_opacity alpha: {band_alpha}/255")





        return JobConfig(
            input_paths=input_paths,
            watermark_paths=wm_paths,
            active_wm_path=getattr(self, '_active_wm_path', wm_paths[0] if wm_paths else None),
            meta_logo_path=getattr(self, '_meta_logo_path', None),
            image_wm=ImageWatermarkSpec(
                enabled=bool(self.options.chk_img_wm.isChecked()),
                use_multi=bool(self.options.chk_multi_wm.isChecked()),
                count=int(self.options.spin_wm_count.value()),
                opacity=int(self.options.spin_wm_opacity.value()),
                scale_pct=int(self.options.spin_wm_scale.value()),
            ),
            text_wm=TextSpec(
                enabled=bool(self.options.chk_text.isChecked()),
                text=str(self.options.txt_text.toPlainText()),
                font_key=str(self.options.cmb_font.currentText()).strip(),
                size_pct=float(self.options.spin_text_size_pct.value()),
                opacity=int(self.options.spin_text_opacity.value()),
                bold=bool(self.options.chk_bold.isChecked()),
                italic=bool(self.options.chk_italic.isChecked()),
                underline=bool(self.options.chk_underline.isChecked()),
                color=self.options.btn_text_color.rgb(),
                combine_with_image=bool(self.options.chk_combine.isChecked()),
                align=str(self.options.cmb_text_align.currentText()).lower(),
                bg_enabled=bool(self.options.chk_text_bg.isChecked()),
                bg_color=self.options.btn_text_bg_color.rgb(),
                bg_opacity=opacity_to_alpha(self.options.spin_text_bg_opacity.value()),
                count=int(self.options.spin_text_count.value()),
            ),
            meta=MetaOverlaySpec(
                enabled=bool(self.options.chk_meta.isChecked()),
                template=str(self.options.txt_meta_template.toPlainText()),
                font_key=str(self.options.cmb_meta_font.currentText()).strip(),
                size_pct=float(self.options.spin_meta_size_pct.value()),
                opacity=int(self.options.spin_meta_opacity.value()),
                bold=False,
                italic=False,
                underline=False,
                color=self.options.btn_meta_color.rgb(),
                pos=str(self.options.cmb_meta_pos.currentText()).strip(),
                padding_px=int(self.options.spin_meta_padding.value()),
                align=str(self.options.cmb_meta_align.currentText()).lower(), 
                bg_enabled=bool(self.options.chk_meta_bg.isChecked()),
                bg_color=self.options.btn_meta_bg_color.rgb(),
                bg_opacity=opacity_to_alpha(self.options.spin_meta_bg_opacity.value()), 
                logo_enabled=bool(self.options.chk_meta_logo.isChecked()),
                logo_path=getattr(self, '_meta_logo_path', None) or "",
                logo_position=str(self.options.cmb_meta_logo_pos.currentText()).lower(),
            ),
            band=BandSpec(
                enabled=bool(self.options.chk_band.isChecked()),
                position=self.options.band_position(),
                size_px=int(self.options.spin_band_size.value()),
                opacity=opacity_to_alpha(self.options.spin_band_opacity.value()),
                color=self.options.btn_band_color.rgb(),
                top_enabled=bool(self.options.chk_band_top.isChecked()),
                bottom_enabled=bool(self.options.chk_band_bottom.isChecked()),
            ),
            exif=ExifSpec(mode=exif_mode, custom_keep_keys=custom_keys),
            output=OutputSpec(
                format=str(self.options.cmb_format.currentText()).strip(),
                quality=int(self.options.spin_quality.value()),
                overwrite=bool(self.options.chk_overwrite.isChecked()),
                output_dir=output_dir,
                resize_width=int(self.options.spin_resize_width.value()),
            ),
            preview=PreviewSpec(
                movable=(placement_mode == "manual"),
                min_distance_px=self.options.min_distance(),
                placement_mode=placement_mode,
                fixed_anchor_img=self.options.fixed_anchor_img(),
                fixed_anchor_text=self.options.fixed_anchor_text(),
            ),
            batch_placement_mode=self.options.batch_mode(),
        )


    # ========================================
    # 10. 일괄 작업
    # ========================================

    @Slot()
    def _on_run_batch(self) -> None:
        if self._is_running:
            return

        # 재시작 시 플래그 초기화 (중요!)
        self._stop_requested = False
        self._batch_stopping = False
        self._stop_flag = False

        cfg = self._collect_cfg()
        if not cfg.input_paths:
            QMessageBox.warning(self, "Batch Run", "No input images.")
            return

        self._apply_running_ui(True)
        self._stop_flag = False

        self.pbar.setRange(0, max(1, len(cfg.input_paths)))
        self.pbar.setValue(0)
        
        max_workers = min(max(os.cpu_count() or 4, 2), 8)
        self.lbl_status.setText(f"Batch running (parallel workers: {max_workers})...")

        def job(signals: WorkerSignals):
            wm_images = []
            
            if cfg.image_wm.enabled:
                if cfg.image_wm.use_multi:
                    if cfg.watermark_paths:
                        try:
                            wm_images = _load_wm_images(cfg.watermark_paths)
                            debug_print(f"[DEBUG BATCH] Loaded {len(wm_images)} watermarks (multi mode)")
                        except Exception:
                            import traceback
                            err = traceback.format_exc()
                            print(err)
                            wm_images = []
                    else:
                        warning_print("Multi mode but no watermark paths")
                else:
                    if cfg.active_wm_path:
                        try:
                            wm_images = _load_wm_images([cfg.active_wm_path])
                            debug_print(f"[DEBUG BATCH] Loaded active watermark: {cfg.active_wm_path}")
                        except Exception:
                            import traceback
                            err = traceback.format_exc()
                            print(err)
                            wm_images = []
                    else:
                        warning_print("Image watermark enabled but no active watermark set - skipping watermarks")
                        wm_images = []
            else:
                debug_print("[DEBUG BATCH] Image watermark disabled")
            
            assets = RenderAssets(font_bytes_map=self.font_bytes_map, wm_images_rgba=wm_images)
            cfg_single = cfg

            def placements_provider(src_path: str):
                
                current_mode = self.options.placement_mode()
                debug_print(f"[DEBUG BATCH] Placement mode: {current_mode}")
                
                try:
                    im, _ = open_image_safe(src_path, apply_orientation=True)
                    w, h = im.size
                except RuntimeError as e:
                    error_print(f"[BATCH] Unsupported format: {src_path}: {e}")
                    return []
                except Exception as e:
                    error_print(f"[BATCH] Failed to open image {src_path}: {e}")
                    return []

                # 밴드 적용 후 캔버스 크기 계산
                canvas_w, canvas_h = w, h
                if cfg_single.band.enabled and cfg_single.band.position == "outside":
                    band_h = int(cfg_single.band.size_px)
                    extra_top = band_h if cfg_single.band.top_enabled else 0
                    extra_bottom = band_h if cfg_single.band.bottom_enabled else 0
                    canvas_h += extra_top + extra_bottom
                    debug_print(f"[DEBUG BATCH] Band outside: canvas {h} -> {canvas_h}")
                
                if current_mode == "manual":
                    # 원본 placements 사용
                    if hasattr(self, '_original_placements') and self._original_placements:
                        debug_print(f"[DEBUG BATCH] Using original placements: {len(self._original_placements)}")
                        placements_to_use = list(self._original_placements)
                    else:
                        debug_print(f"[DEBUG BATCH] Using current placements: {len(self._placements)}")
                        placements_to_use = list(self._placements)
                    
                    # 비어있으면 자동 생성
                    if not placements_to_use:
                        debug_print(f"[DEBUG BATCH] No placements, auto-generating")
                        return build_auto_placements(
                            canvas_size=(canvas_w, canvas_h),
                            cfg=cfg_single,
                            wm_images_rgba=assets.wm_images_rgba,
                            font_bytes_map=assets.font_bytes_map,
                        )
                    
                    debug_print(f"[DEBUG BATCH] Using {len(placements_to_use)} placements")
                    return placements_to_use
                
                # Random/Fixed 모드: 자동 생성
                debug_print(f"[DEBUG BATCH] Auto-generating placements for {current_mode}")
                return build_auto_placements(
                    canvas_size=(canvas_w, canvas_h),
                    cfg=cfg_single,
                    wm_images_rgba=assets.wm_images_rgba,
                    font_bytes_map=assets.font_bytes_map,
                )

            def stop_requested() -> bool:
                return bool(self._stop_requested) 

            def emit_progress(p: BatchProgress) -> None:
                if self._stop_requested:  # ← 이 줄 추가
                    debug_print(f"[DEBUG] Progress blocked (stopping) {p.done}/{p.total}")
                    return
                signals.progress.emit(p)

            report = self._batch_service.run(
                cfg=cfg,
                assets=assets,
                placements_provider=placements_provider,
                stop_requested=stop_requested,
                emit_progress=emit_progress,
                max_workers=max_workers,
            )
            return report

        worker = RunnableWorker(job)
        worker.signals.progress.connect(self._on_batch_progress)
        worker.signals.finished.connect(self._on_batch_done)
        self._worker_pool.start(worker)


    def _on_run_single(self) -> None:
        """단일 파일 처리 (미리보기 파일)"""
        if self._is_running:
            return
        
        # 재시작 시 플래그 초기화
        self._stop_requested = False
        self._batch_stopping = False
        self._stop_flag = False


        selected = self._selected_image()
        if not selected:
            QMessageBox.warning(self, "Single File Run", "No image selected.")
            return
        
        cfg = self._collect_cfg()
        
        # 선택된 파일만 처리하도록 input_paths 변경
        cfg_single = JobConfig(
            input_paths=[selected],
            watermark_paths=cfg.watermark_paths,
            active_wm_path=cfg.active_wm_path,
            meta_logo_path=cfg.meta_logo_path,
            image_wm=cfg.image_wm,
            text_wm=cfg.text_wm,
            meta=cfg.meta,
            band=cfg.band,
            exif=cfg.exif,
            output=cfg.output,
            preview=cfg.preview,
            batch_placement_mode=cfg.batch_placement_mode,
        )

        self._apply_running_ui(True)
        self._stop_flag = False
        
        self.pbar.setRange(0, 1)
        self.pbar.setValue(0)
        self.lbl_status.setText("Processing single image...")
        
        def job(signals: WorkerSignals):
            wm_images = []
            
            if cfg_single.image_wm.enabled:
                if cfg_single.image_wm.use_multi:
                    if cfg_single.watermark_paths:
                        try:
                            wm_images = _load_wm_images(cfg_single.watermark_paths)
                            debug_print(f"[DEBUG SINGLE] Loaded {len(wm_images)} watermarks (multi mode)")
                        except Exception:
                            import traceback
                            err = traceback.format_exc()
                            print(err)
                            wm_images = []
                    else:
                        warning_print("Multi mode but no watermark paths")
                else:
                    if cfg_single.active_wm_path:
                        try:
                            wm_images = _load_wm_images([cfg_single.active_wm_path])
                            debug_print(f"[DEBUG SINGLE] Loaded active watermark: {cfg_single.active_wm_path}")
                        except Exception:
                            import traceback
                            err = traceback.format_exc()
                            print(err)
                            wm_images = []
                    else:
                        warning_print("Image watermark enabled but no active watermark set - skipping watermarks")
                        wm_images = []
            else:
                debug_print("[DEBUG SINGLE] Image watermark disabled")
            
            assets = RenderAssets(font_bytes_map=self.font_bytes_map, wm_images_rgba=wm_images)
            
            def placements_provider(src_path: str):
                
                current_mode = self.options.placement_mode()
                debug_print(f"[DEBUG SINGLE] Placement mode: {current_mode}")
                debug_print(f"[DEBUG SINGLE] self._placements count: {len(self._placements)}")
                debug_print(f"[DEBUG SINGLE] self._original_placements exists: {self._original_placements is not None}")
                if self._original_placements:
                    debug_print(f"[DEBUG SINGLE] self._original_placements count: {len(self._original_placements)}")
                
                # 수정: open_image_safe 사용
                try:
                    im, img_meta = open_image_safe(src_path, apply_orientation=True)
                    w, h = im.size

                except RuntimeError as e:
                    signals.progress.emit(BatchProgress(
                        total=1, done=0,
                        current_path=src_path,
                        status=f"HEIC 미지원",
                        message=str(e)
                    ))
                    raise
                
                except Exception as e:
                    error_print(f"[SINGLE] Failed to open image {src_path}: {e}")
                    raise

                # 밴드 적용 후 캔버스 크기 계산
                canvas_w, canvas_h = w, h
                if cfg_single.band.enabled and cfg_single.band.position == "outside":
                    band_h = int(cfg_single.band.size_px)
                    extra_top = band_h if cfg_single.band.top_enabled else 0
                    extra_bottom = band_h if cfg_single.band.bottom_enabled else 0
                    canvas_h += extra_top + extra_bottom
                    debug_print(f"[DEBUG SINGLE] Band outside: canvas height {h} -> {canvas_h}")
                
                # 메타데이터 영역 계산 (밴드 오프셋 포함)
                band_top_offset = 0
                band_bottom_offset = 0
                if cfg_single.band.enabled and cfg_single.band.position == "inside":
                    band_top_offset, band_bottom_offset = get_band_offset(cfg_single.band)
                
                reserved_area = _calculate_metadata_area(
                    canvas_w, 
                    canvas_h, 
                    cfg_single,
                    band_top_offset,
                    band_bottom_offset
                )
                
                if reserved_area:
                    debug_print(f"[DEBUG SINGLE] Metadata reserved area: {reserved_area}")
                
                # Manual 모드 처리
                if current_mode == "manual":
                    # 원본 크기 placements 사용 (리사이즈된 경우)
                    if hasattr(self, '_original_placements') and self._original_placements:
                        debug_print(f"[DEBUG SINGLE] Using original placements: {len(self._original_placements)}")
                        placements_to_use = list(self._original_placements)
                    else:
                        # 리사이즈 안된 경우 현재 placements 사용
                        debug_print(f"[DEBUG SINGLE] Using current placements: {len(self._placements)}")
                        placements_to_use = list(self._placements)
                    
                    # placements가 비어있으면 자동 생성
                    if not placements_to_use:
                        debug_print(f"[DEBUG SINGLE] No placements found in manual mode, auto-generating")
                        return build_auto_placements(
                            canvas_size=(canvas_w, canvas_h),
                            cfg=cfg_single,
                            wm_images_rgba=assets.wm_images_rgba,
                            font_bytes_map=assets.font_bytes_map,
                        )
                    
                    # placements 출력
                    debug_print(f"[DEBUG SINGLE] Using {len(placements_to_use)} placements:")
                    for p in placements_to_use:
                        print(f"  - {p.overlay_id}: ({p.rect.x}, {p.rect.y}) {p.rect.w}x{p.rect.h}")
                    
                    return placements_to_use
                
                # Random/Fixed 모드: 자동 생성
                debug_print(f"[DEBUG SINGLE] Auto-generating placements for mode: {current_mode}")
                placements = build_auto_placements(
                    canvas_size=(canvas_w, canvas_h),
                    cfg=cfg_single,
                    wm_images_rgba=assets.wm_images_rgba,
                    font_bytes_map=assets.font_bytes_map,
                )
                debug_print(f"[DEBUG SINGLE] Generated {len(placements)} placements")
                return placements

            def stop_requested() -> bool:
                return bool(self._stop_requested)
            
            def emit_progress(p: BatchProgress) -> None:
                if self._stop_requested:  # 추가
                    return
                signals.progress.emit(p)
            
            report = self._batch_service.run(
                cfg=cfg_single,
                assets=assets,
                placements_provider=placements_provider,
                stop_requested=stop_requested,
                emit_progress=emit_progress,
                max_workers=1,
            )
            return report
        
        worker = RunnableWorker(job)
        worker.signals.progress.connect(self._on_batch_progress)
        worker.signals.finished.connect(self._on_batch_done)
        self._worker_pool.start(worker)


    @Slot(object)
    def _on_batch_progress(self, p: BatchProgress) -> None:
        self.pbar.setValue(int(p.done))
        tail = f" [{p.status}]" if p.status else ""
        self.lbl_status.setText(f"{p.done}/{p.total} : {p.current_path}{tail}")


    @Slot(object)
    def _on_batch_done(self, result: WorkerResult) -> None:
        """배치 작업 완료 핸들러"""
        self._apply_running_ui(False)

        # 완료 후 플래그 초기화
        was_stopped = self._stop_flag
        self._is_running = False
        self._stop_requested = False
        self._batch_stopping = False
        self._stop_flag = False

        # 프로그레스 바 100% 고정
        self.pbar.setMaximum(100)
        self.pbar.setValue(100)
        
        if not result.ok:
            self.lbl_status.setText("Batch error")
            self._show_error("Batch Error", "An error occurred during batch processing.", result.error or "")
            return
        
        report: BatchReport = result.payload
        
        # counts() 메서드 사용
        ok_count, skip_count, err_count = report.counts()
        
        # 중지 시 실제 생성 파일 카운트
        was_stopped = self._stop_flag  # 기존 체크
        
        if was_stopped:
            # 실제 output 폴더에서 생성된 파일 수 확인
            cfg = self._collect_cfg()
            output_dir = cfg.output.output_dir or ""
            if output_dir and os.path.exists(output_dir):
                generated_files = len([
                    f for f in os.listdir(output_dir) 
                    if f.endswith(('_wm.jpg', '_wm.png', '_wm.webp'))  # 출력 파일 패턴
                ])
                self.lbl_status.setText(f"⏹️ Stopped: {generated_files} files generated")
                info_print(f"[BATCH STOP] Generated {generated_files} files (reported OK: {ok_count})")
            else:
                self.lbl_status.setText(f"⏹️ Stopped: {ok_count} OK, {err_count} ERR")
        else:
            self.lbl_status.setText(f"Done: {ok_count} OK, {err_count} ERR, {skip_count} SKIP")
            info_print(f"[BATCH] Complete: {ok_count}/{report.total_count}")

        # 히스토리 저장 (실제 생성된 파일만)
        ok_rows = [r for r in report.rows if r.status == "OK" and r.out_path]
        
        if ok_rows:
            first_row = ok_rows[0]
            output_dir = os.path.dirname(first_row.out_path) if first_row.out_path else ""
            cfg = self._collect_cfg()
            
            item = HistoryItem(
                ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                input_count=len(ok_rows),
                output_dir=output_dir,
                format=cfg.output.format,
                first_file=first_row.src_path,
                first_output=first_row.out_path,
            )
            
            try:
                self._history_repo.append(item)
                info_print(f"History saved: {len(ok_rows)} files", flush=True)
            except Exception as e:
                error_print(f"Failed to save history: {e}", flush=True)
        
        self._refresh_history()
        
        # 요약 다이얼로그
        summary_dlg = BatchSummaryDialog(report, parent=self)
        code = summary_dlg.exec()
        
        if code == QDialog.DialogCode.Accepted:
            cfg = self._collect_cfg()
            out_dir = cfg.output.output_dir or (
                os.path.dirname(cfg.input_paths[0]) 
                if cfg.input_paths else ""
            )
            detail_dlg = BatchReportDialog(report, output_dir=out_dir, parent=self)
            detail_code = detail_dlg.exec()
            
            if detail_code == 2:
                failed = detail_dlg.failed_paths()
                if failed:
                    self.lst_images.clear()
                    self.lst_images.add_paths(failed)
                    self.lbl_status.setText(f"Retry list loaded: {len(failed)} item(s)")


    @Slot()
    def _on_stop(self) -> None:
        if not self._is_running:
            return
        
        # 두 플래그 모두 세우기
        self._stop_flag = True
        self._stop_requested = True
        
        # 사용자에게 즉시 피드백
        self.lbl_status.setText("⏹️ Stopping... (현재 작업 완료 대기)")
        self.btn_stop.setEnabled(False)

        # 리스트 추가 강제 중단
        self.lst_images.cancel_add()
        self.lst_wms.cancel_add()
        
        # 대화상자 닫기
        for dlg in self.findChildren(QDialog):
            dlg.close()

        self.lbl_status.setText("Stop requested")
        self._apply_running_ui(False)




    # ========================================
    # 11. 프리셋 관리
    # ========================================

    def _refresh_presets(self) -> None:
        """프리셋 목록 새로고침"""
        try:
            preset_names = self._preset_repo.list_presets()
            self.preset_panel.set_presets(preset_names)
            
            # 새로고침 후 현재 프리셋 다시 적용
            current = self.preset_panel.current_preset()
            if current:
                self._on_preset_changed(current)
                
        except Exception as e:
            error_print(f"Failed to load presets: {e}")
            self.preset_panel.set_presets([])


    @Slot(str)
    def _on_preset_changed(self, display_name: str) -> None:
        name = self.preset_panel.current_preset()
        """프리셋 변경 시그널 수신"""
        if self._is_running:
            return

        # Auto Save에서 나갈 때 현재 설정 저장
        previous = self.preset_panel.get_previous_preset()
        if previous == "Auto Save" and name != "Auto Save":
            try:
                cfg = self._collect_cfg()
                payload = cfg_to_dict(cfg)
                payload["placements"] = placements_to_list(self._placements)
                payload["exif"] = {
                    "mode": cfg.exif.mode,
                    "custom_keep_keys": list(cfg.exif.custom_keep_keys or []),
                }
                self._preset_repo.save(Preset(name="Auto Save", payload=payload))
                info_print("Auto Save updated (before switching)")
            except Exception as exc:
                error_print(f"Failed to auto-save: {exc}")

        # 새 프리셋 로드
        if name == "Default":
            self._load_default_preset()
            self.lbl_status.setText("Default preset loaded")
        elif name == "Auto Save":
            self._load_auto_save_preset()
            self.lbl_status.setText("Auto Save preset loaded")
        else:
            # 사용자 프리셋 로드
            try:
                preset = self._preset_repo.load(name)
                p = preset.payload or {}
                self._placements = placements_from_list(p.get("placements", []))
                
                # 수정: EXIF 키 복원
                exif = p.get("exif", {}) or {}
                self._exif_custom_keep_keys = list(exif.get("custom_keep_keys", []) or [])
                debug_print(f"[DEBUG] Loaded EXIF custom keys: {self._exif_custom_keep_keys}")
                
                self._apply_preset_to_ui(p)
                if self._selected_image:
                    self._on_preview()
                self.lbl_status.setText(f"Preset loaded: {name}")
                info_print(f"Preset loaded: {name}")
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))
                error_print(f"Failed to load preset '{name}': {exc}")

        # 이전 프리셋 업데이트
        self.preset_panel.update_previous_preset(name)


    @Slot()
    def _on_save_preset(self) -> None:
        if self._is_running:
            return

        # 현재 프리셋이 뭐든 상관 없이, 항상 "새 이름"을 받는다
        name, ok = self._show_preset_save_dialog()
        if not ok or not name.strip():
            return
        name = name.strip()

        # 예약 이름 보호 (표시명이 아니라 실제 저장명 기준)
        if name.lower() in {"default", "auto save"}:
            QMessageBox.warning(
                self,
                "Reserved Name",
                f"'{name}' is a system reserved preset name.\nPlease use another name."
            )
            return

        # 이하 기존 덮어쓰기 확인 + 저장 로직 그대로
        try:
            existing = self._preset_repo.list_presets()
            if name in existing:
                ans = QMessageBox.question(
                    self,
                    "Overwrite",
                    f"Preset '{name}' already exists. Overwrite?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
        except Exception:
            pass

        cfg = self._collect_cfg()
        
        # PreviewSpec을 placement_mode='random'으로 교체
        cfg = replace(cfg, preview=replace(cfg.preview, placement_mode="random"))
        
        payload = cfg_to_dict(cfg)
        
        # placements는 저장하지 않음 (random 모드이므로 불필요)
        payload["placements"] = []
        payload["exif"] = {
            "mode": cfg.exif.mode,
            "custom_keep_keys": list(cfg.exif.custom_keep_keys or []),
        }
        debug_print(f"[DEBUG] Preset payload exif: {payload['exif']}")

        try:
            self._preset_repo.save(Preset(name=name, payload=payload))
            self.lbl_status.setText(f"Preset saved: {name} (placement: random)")
            info_print(f"Preset saved: {name} (placement_mode: random)")
            self._refresh_presets()
            self.preset_panel.select_preset(name)
        except Exception as exc:
            QMessageBox.critical(self, "Error", str(exc))
            error_print(f"Failed to save preset: {exc}")


    def _show_preset_save_dialog(self) -> tuple[str, bool]:
        dialog = QDialog(self)
        dialog.setWindowTitle("Save Preset")
        dialog.resize(300, 100)  # 즉시 적용
        
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Enter preset name:"))
        line_edit = QLineEdit(self.preset_panel.current_preset() or "")
        layout.addWidget(line_edit)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return line_edit.text().strip(), True
        return "", False
    

    @Slot(str)
    def _on_delete_preset(self, name: str) -> None:
        """프리셋 삭제"""
        if self._is_running:
            return

        if not name or name == "Default":
            return

        ans = QMessageBox.question(
            self,
            "Delete Preset",
            f"Delete preset '{name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if ans != QMessageBox.StandardButton.Yes:
            return

        try:
            path = os.path.join(self._preset_repo._preset_dir, f"{name}.json")
            if os.path.exists(path):
                os.remove(path)
                info_print(f"Preset deleted: {name}")
                self.lbl_status.setText(f"Preset deleted: {name}")
                
                # 프리셋 목록 새로고침 (Default로 자동 선택됨)
                self._refresh_presets()
            else:
                warning_print(f"Preset file not found: {path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete preset:\n{e}")
            error_print(f"Failed to delete preset '{name}': {e}")


    def _apply_preset_to_ui(self, payload: dict) -> None:
        """프리셋 데이터를 UI에 적용"""

        try:
            has_fonts = bool(self.font_bytes_map)

            # Image Watermark
            img_wm = payload.get("image_wm", {})
            if img_wm:
                self.options.chk_img_wm.setChecked(img_wm.get("enabled", False))
                self.options.chk_multi_wm.setChecked(img_wm.get("use_multi", False))
                self.options.spin_wm_count.setValue(img_wm.get("count", 1))
                self.options.spin_wm_opacity.setValue(img_wm.get("opacity", 100))
                self.options.spin_wm_scale.setValue(img_wm.get("scale_pct", 100))

            # Text Watermark
            text_wm = payload.get("text_wm", {})
            if text_wm and has_fonts:  # 폰트 있을 때만
                self.options.chk_text.setChecked(text_wm.get("enabled", False))
                self.options.txt_text.setPlainText(text_wm.get("text", ""))
                self.options.spin_text_size_pct.setValue(text_wm.get("size_pct", 5.0))
                self.options.spin_text_opacity.setValue(text_wm.get("opacity", 100))
                self.options.chk_bold.setChecked(text_wm.get("bold", False))
                self.options.chk_italic.setChecked(text_wm.get("italic", False))
                self.options.chk_underline.setChecked(text_wm.get("underline", False))
                self.options.chk_combine.setChecked(text_wm.get("combine_with_image", False))
                self.options.chk_text_bg.setChecked(text_wm.get("bg_enabled", False))

                bg_opacity_raw = text_wm.get("bg_opacity", 80)
                if bg_opacity_raw > 100:
                    bg_opacity_ui = alpha_to_opacity(bg_opacity_raw)
                else:
                    bg_opacity_ui = bg_opacity_raw
                self.options.spin_text_bg_opacity.setValue(bg_opacity_ui)

                self.options.spin_text_count.setValue(text_wm.get("count", 1))

                # Font
                font_key = text_wm.get("font_key", "")
                if font_key:
                    idx = self.options.cmb_font.findText(font_key)
                    if idx >= 0:
                        self.options.cmb_font.setCurrentIndex(idx)
                
                # Align
                align = text_wm.get("align", "center")
                idx = self.options.cmb_text_align.findText(align.title())
                if idx >= 0:
                    self.options.cmb_text_align.setCurrentIndex(idx)
                
                # Color
                color = text_wm.get("color")
                if color:
                    self.options.btn_text_color.set_rgb(color)
                
                # BG Color
                bg_color = text_wm.get("bg_color")
                if bg_color:
                    self.options.btn_text_bg_color.set_rgb(bg_color)

            elif text_wm and not has_fonts:
                warning_print("[PRESET] Text watermark settings ignored (no fonts)")
                self.options.chk_text.setChecked(False)

            # Metadata
            meta = payload.get("meta", {})
            if meta and has_fonts:  # 폰트 있을 때만
                self.options.chk_meta.setChecked(meta.get("enabled", False))
                self.options.txt_meta_template.setPlainText(meta.get("template", ""))
                self.options.spin_meta_size_pct.setValue(meta.get("size_pct", 3.0))
                self.options.spin_meta_opacity.setValue(meta.get("opacity", 100))
                self.options.spin_meta_padding.setValue(meta.get("padding_px", 20))
                self.options.chk_meta_bg.setChecked(meta.get("bg_enabled", False))

                bg_opacity_raw = meta.get("bg_opacity", 80)
                bg_opacity_ui = alpha_to_opacity(bg_opacity_raw) if bg_opacity_raw > 100 else bg_opacity_raw
                self.options.spin_meta_bg_opacity.setValue(bg_opacity_ui)

                self.options.chk_meta_logo.setChecked(meta.get("logo_enabled", False))
                
                # Font
                font_key = meta.get("font_key", "")
                if font_key:
                    idx = self.options.cmb_meta_font.findText(font_key)
                    if idx >= 0:
                        self.options.cmb_meta_font.setCurrentIndex(idx)
                
                # Position
                pos = meta.get("pos", "bottom")
                idx = self.options.cmb_meta_pos.findText(pos.title())
                if idx >= 0:
                    self.options.cmb_meta_pos.setCurrentIndex(idx)
                
                # Align
                align = meta.get("align", "center")
                idx = self.options.cmb_meta_align.findText(align.title())
                if idx >= 0:
                    self.options.cmb_meta_align.setCurrentIndex(idx)
                
                # Logo Position
                logo_pos = meta.get("logo_position", "left")
                idx = self.options.cmb_meta_logo_pos.findText(logo_pos.title())
                if idx >= 0:
                    self.options.cmb_meta_logo_pos.setCurrentIndex(idx)
                
                # Color
                color = meta.get("color")
                if color:
                    self.options.btn_meta_color.set_rgb(color)
                
                # BG Color
                bg_color = meta.get("bg_color")
                if bg_color:
                    self.options.btn_meta_bg_color.set_rgb(bg_color)

            elif meta and not has_fonts:
                warning_print("[PRESET] Metadata settings ignored (no fonts)")
                self.options.chk_meta.setChecked(False)

            # Band
            band = payload.get("band", {})
            if band:
                self.options.chk_band.setChecked(band.get("enabled", False))
                self.options.spin_band_size.setValue(band.get("size_px", 50))

                band_opacity_raw = band.get("opacity", 80)
                band_opacity_ui = alpha_to_opacity(band_opacity_raw) if band_opacity_raw > 100 else band_opacity_raw
                self.options.spin_band_opacity.setValue(band_opacity_ui)

                self.options.chk_band_top.setChecked(band.get("top_enabled", False))
                self.options.chk_band_bottom.setChecked(band.get("bottom_enabled", False))
                
                # Position (inside/outside)
                position = band.get("position", "inside")
                if position == "inside":
                    self.options.radio_band_inside.setChecked(True)
                else:
                    self.options.radio_band_outside.setChecked(True)
                
                # Color
                color = band.get("color")
                if color:
                    self.options.btn_band_color.set_rgb(color)

            # EXIF
            exif = payload.get("exif", {})
            if exif:
                mode = exif.get("mode", "keep_all")  # 기본값도 "keep_all"로 변경
                
                # title() 제거 - 있는 그대로 찾기
                idx = self.options.cmb_exif.findText(mode)
                if idx >= 0:
                    self.options.cmb_exif.setCurrentIndex(idx)
                    debug_print(f"[DEBUG] EXIF mode restored from preset: '{mode}'")
                else:
                    # 못 찾으면 기본값
                    debug_print(f"[DEBUG] EXIF mode '{mode}' not found, using keep_all")
                    self.options.cmb_exif.setCurrentText("keep_all")

            # Output
            output = payload.get("output", {})
            if output:
                fmt = output.get("format", "jpg")
                idx = self.options.cmb_format.findText(fmt.upper())
                if idx >= 0:
                    self.options.cmb_format.setCurrentIndex(idx)
                
                self.options.spin_quality.setValue(output.get("quality", 95))
                self.options.chk_overwrite.setChecked(output.get("overwrite", False))
                self.options.spin_resize_width.setValue(output.get("resize_width", 0))
                
                output_dir = output.get("output_dir", "")
                if output_dir:
                    self.options.txt_out_dir.setText(output_dir)

            # Placement 설정 (무조건 random으로 복원)
            preview = payload.get("preview", {})
            if preview:
                # placement_mode는 무조건 random
                self.options.set_placement_mode("random") 
                
                # min_distance는 복원
                min_dist = preview.get("min_distance_px", 50)
                self.options.set_min_distance(min_dist) 
                
                info_print("Placement mode forced to 'random' from preset")
            
            # Placements 초기화
            self._placements = []
            self._original_placements = None
            
            info_print("Preset applied to UI (placement_mode: random)")
            
        except Exception as e:
            error_print(f"Error applying preset to UI: {e}")
            traceback.print_exc()


    def _load_auto_save_preset(self) -> None:
        """Auto Save 프리셋 로드"""
        try:
            preset = self._preset_repo.load("Auto Save")
            if preset and preset.payload:
                # 기존 로직 그대로 (완벽)
                p = preset.payload or {}
                self._placements = placements_from_list(p.get("placements", []))
                
                exif = p.get("exif", {}) or {}
                self._exif_custom_keep_keys = list(exif.get("custom_keep_keys", []) or [])
                
                self._apply_preset_to_ui(p)
                
                if self._selected_image:
                    self._on_preview()
                    
                info_print("Auto Save preset loaded")
            else:
                # Auto Save 없으면 Default 로드 (생성 안함)
                info_print("No Auto Save preset found, using Default")
                self._load_default_preset()
        except Exception as e:
            error_print(f"Failed to load Auto Save: {e}")
            self._load_default_preset()


    def _load_default_preset(self) -> None:
        """Default 프리셋의 고정 초기값 로드"""
        info_print("Loading Default preset values")
        
        # ========== Image Watermark ==========
        self.options.chk_img_wm.setChecked(True)
        self.options.chk_multi_wm.setChecked(False)
        self.options.spin_wm_count.setValue(5)
        self.options.spin_wm_opacity.setValue(100)
        self.options.spin_wm_scale.setValue(100)
        
        # ========== Text Watermark ==========
        self.options.chk_text.setChecked(True)
        self.options.chk_combine.setChecked(False)
        self.options.txt_text.setPlainText("TEXT")
        self.options.spin_text_size_pct.setValue(3)
        self.options.spin_text_opacity.setValue(100)
        self.options.chk_bold.setChecked(False)
        self.options.chk_italic.setChecked(False)
        self.options.chk_underline.setChecked(False)
        self.options.cmb_text_align.setCurrentText("Center")
        self.options.chk_text_bg.setChecked(False)
        self.options.spin_text_bg_opacity.setValue(80)
        self.options.spin_text_count.setValue(5)
        
        # 폰트: 첫 번째 폰트 선택
        if self.options.cmb_font.count() > 0:
            self.options.cmb_font.setCurrentIndex(0)
        
        # 색상 기본값
        self.options.btn_text_color.set_rgb(Rgb(255, 255, 255))  # 흰색
        self.options.btn_text_bg_color.set_rgb(Rgb(0, 0, 0))     # 검정
        
        # ========== Metadata Overlay ==========
        self.options.chk_meta.setChecked(False)
        self.options.txt_meta_template.setPlainText("")
        self.options.spin_meta_size_pct.setValue(2)
        self.options.spin_meta_opacity.setValue(100)
        self.options.cmb_meta_pos.setCurrentText("BL")
        self.options.spin_meta_padding.setValue(18)
        self.options.cmb_meta_align.setCurrentText("Left")
        self.options.chk_meta_bg.setChecked(False)
        self.options.spin_meta_bg_opacity.setValue(80)
        self.options.chk_meta_logo.setChecked(False)
        self.options.cmb_meta_logo_pos.setCurrentText("Left")
        
        self.options.txt_meta_template.setPlainText(
            "{manufactur} {body}\n"
            "{date}\n"
            "{dist} | ISO {iso} | {sec} | F/{f}"
        )

        # 폰트: 첫 번째 폰트 선택
        if self.options.cmb_meta_font.count() > 0:
            self.options.cmb_meta_font.setCurrentIndex(0)
        
        # 색상 기본값
        self.options.btn_meta_color.set_rgb(Rgb(255, 255, 255))
        self.options.btn_meta_bg_color.set_rgb(Rgb(0, 0, 0))
        
        # ========== Placement ==========
        self.options.radio_placement_random.setChecked(True)
        self.options.spin_min_dist.setValue(100)
        self.options.cmb_fixed_anchor_img.setCurrentText("MC")
        self.options.cmb_fixed_anchor_text.setCurrentText("MC")
        
        # ========== Band ==========
        self.options.chk_band.setChecked(False)
        self.options.radio_band_inside.setChecked(True)
        self.options.spin_band_size.setValue(50)
        self.options.spin_band_opacity.setValue(80)
        self.options.chk_band_top.setChecked(True)
        self.options.chk_band_bottom.setChecked(True)
        self.options.btn_band_color.set_rgb(Rgb(0, 0, 0))
        
        # ========== Output ==========
        self.options.cmb_format.setCurrentText("JPG")
        self.options.spin_quality.setValue(90)
        self.options.spin_resize_width.setValue(0)
        self.options.chk_overwrite.setChecked(False)
        self.options.radio_out_original.setChecked(True)
        self.options.txt_out_dir.clear()
        
        info_print("Default preset loaded")


    def _migrate_preset_opacity_values(self) -> None:
        """
        기존 프리셋 파일의 opacity 값을 0-100 범위로 정규화
        (0-255 alpha 값이 저장된 경우 변환)
        """

        preset_dir = os.path.join(self._preset_repo._preset_dir, "presets")
        if not os.path.exists(preset_dir):
            return
        
        migrated_count = 0
        
        for filename in os.listdir(preset_dir):
            if not filename.endswith(".json"):
                continue
            
            filepath = os.path.join(preset_dir, filename)
            
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                modified = False
                
                # Text watermark bg_opacity
                if "text_wm" in data and "bg_opacity" in data["text_wm"]:
                    val = data["text_wm"]["bg_opacity"]
                    if val > 100:  # 0-255 범위
                        data["text_wm"]["bg_opacity"] = alpha_to_opacity(val)
                        modified = True
                        debug_print(f"[MIGRATION] {filename}: text_bg_opacity {val} → {data['text_wm']['bg_opacity']}")
                
                # Metadata bg_opacity
                if "meta" in data and "bg_opacity" in data["meta"]:
                    val = data["meta"]["bg_opacity"]
                    if val > 100:
                        data["meta"]["bg_opacity"] = alpha_to_opacity(val)
                        modified = True
                        debug_print(f"[MIGRATION] {filename}: meta_bg_opacity {val} → {data['meta']['bg_opacity']}")
                
                # Band opacity
                if "band" in data and "opacity" in data["band"]:
                    val = data["band"]["opacity"]
                    if val > 100:
                        data["band"]["opacity"] = alpha_to_opacity(val)
                        modified = True
                        debug_print(f"[MIGRATION] {filename}: band_opacity {val} → {data['band']['opacity']}")
                
                # 수정된 경우에만 저장
                if modified:
                    with open(filepath, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=2, ensure_ascii=False)
                    migrated_count += 1
                    info_print(f"Migrated preset: {filename}")
            
            except Exception as e:
                error_print(f"Failed to migrate preset {filename}: {e}")
        
        if migrated_count > 0:
            info_print(f"Migrated {migrated_count} preset(s) to new opacity format")


    # ========================================
    # 12. 히스토리 관리
    # ========================================

    def _reload_history(self) -> None:
        """기록 새로고침"""
        items = self._history_repo.load()
        self.history_panel.set_items(items)


    def _refresh_history(self) -> None:
        try:
            items = self._history_repo.load()
        except Exception:
            err = traceback.format_exc()
            print(err)  # 콘솔에도 남김            
            items = []
        self.history_panel.set_items(items)


    def _on_history_clear_requested(self) -> None:
        """기록 삭제"""
        try:
            self._history_repo.clear()
            self._reload_history()
            QMessageBox.information(self, "Done", "All history has been deleted.")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to delete history:\n{e}")


    # ========================================
    # 13. UI 상태 관리
    # ========================================

    def _apply_running_ui(self, running: bool) -> None:
        self.btn_run_single.setEnabled(not running) 
        self._is_running = bool(running)

        # 실행 중에는 Stop만 가능하게
        self.btn_stop.setEnabled(running)
        self.btn_run.setEnabled(not running)
        self.btn_preview.setEnabled(not running)

        self.btn_add_images.setEnabled(not running)
        self.btn_add_wms.setEnabled(not running)

        self.lst_images.setEnabled(not running)
        self.lst_wms.setEnabled(not running)
        self.options.setEnabled(not running)
        self.preset_panel.setEnabled(not running)
        self.history_panel.setEnabled(not running)

        if not running:
            self._stop_flag = False


    def _reset_clearing_flags(self) -> None:
        """클리어 플래그 해제"""
        self._clearing_in_progress = False
        self._list_clearing = False
        debug_print("[DEBUG] Clearing flags reset")


    # ========================================
    # 14. 에러 처리
    # ========================================

    def _show_error(self, title: str, message: str, details: str = "") -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(title)
        box.setText(message)
        if details:
            box.setDetailedText(details)
        box.exec()


    def _critical_with_details(self, title: str, text: str, details: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(title)
        box.setText(text)
        box.setDetailedText(details or "(no details)")
        box.exec()


    # ========================================
    # 15. 정리 및 종료
    # ========================================

    @Slot()
    def _on_clear_all(self) -> None:
        """모두 지우기 (직접 호출 - 컨텍스트 메뉴 등)"""
        debug_print("[DEBUG] Clear all triggered (direct call)")
        
        # 워커 중단
        if self._is_running:
            self._stop_all_workers()
        
        # Lock으로 중복 실행 방지
        with self._clear_lock:
            if self._clearing_in_progress:
                debug_print("[DEBUG] Already clearing, skipped")
                return
            self._clearing_in_progress = True
            self._list_clearing = True
        
        try:
            # 리스트 클리어 (여기서 all_cleared 시그널 발생)
            self.lst_images.clear_all()
            self.image_paths.clear()
            
            # 미리보기 클리어 (줌 100%)
            self.preview_view.clear()
            self._placements.clear()
            self._original_placements = None
            self.lbl_status.setText("No images")
            self.preview_view.clear()
            info_print("Image list cleared") 
        
        finally:
            # 500ms 후 플래그 해제
            QTimer.singleShot(500, self._reset_clearing_flags_safe)


    def _clear_flag_reset(self) -> None:
        """클리어 플래그 해제"""
        self._clearing_in_progress = False
        self._list_clearing = False
        debug_print("[DEBUG] Clear flags reset")


    def _stop_all_workers(self) -> None:
        """모든 워커 중단"""
        debug_print("[DEBUG] Stopping all workers...")
        
        # 실행 중 플래그 해제
        was_running = self._is_running
        self._is_running = False
        
        # WorkerPool 정리
        if hasattr(self, '_worker_pool') and self._worker_pool:
            try:
                active = self._worker_pool.active_thread_count()
                if active > 0:
                    debug_print(f"[DEBUG] Clearing {active} active worker(s)")
                    self._worker_pool.clear()
                    self._worker_pool.wait_all(200)
            except Exception as e:
                error_print(f"Worker stop error: {e}")
        
        # UI 리셋
        if hasattr(self, 'pbar') and self.pbar:
            self.pbar.setValue(0)
        
        if was_running:
            self._apply_running_ui(False)
        
        debug_print("[DEBUG] All workers stopped")

