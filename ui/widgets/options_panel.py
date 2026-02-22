from __future__ import annotations

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QSpacerItem,
    QSizePolicy,
    QDoubleSpinBox,
)

from ui.widgets.color_button import ColorButton
from domain.entities import Rgb


class ClickableLabel(QLabel):
    """더블클릭 가능한 라벨"""
    doubleClicked = Signal()
    
    def mouseDoubleClickEvent(self, event):
        self.doubleClicked.emit()
        super().mouseDoubleClickEvent(event)


class OptionsPanel(QWidget):
    changed = Signal()
    move_clicked = Signal()
    lock_clicked = Signal()


    # ---------- 초기화/빌드 ----------

    def __init__(self) -> None:
        super().__init__()
        # 폭 고정
        self.setMinimumWidth(520)
        self.setMaximumWidth(520)

        # ========== Placement mode (복원) ==========
        self.radio_placement_random = QRadioButton("Random Placement")
        self.radio_placement_fixed = QRadioButton("Fixed Placement")
        self.radio_placement_manual = QRadioButton("Free Placement (beta)")
        self.radio_placement_random.setChecked(True)
        
        self.placement_group = QButtonGroup(self)
        self.placement_group.addButton(self.radio_placement_random, 1)
        self.placement_group.addButton(self.radio_placement_fixed, 2)
        self.placement_group.addButton(self.radio_placement_manual, 3)
        
        # Fixed 모드 앵커 설정
        self.cmb_fixed_anchor_img = QComboBox()
        self.cmb_fixed_anchor_img.addItems(["TL", "TC", "TR", "ML", "MC", "MR", "BL", "BC", "BR"])
        self.cmb_fixed_anchor_img.setCurrentText("MC")
        
        self.cmb_fixed_anchor_text = QComboBox()
        self.cmb_fixed_anchor_text.addItems(["TL", "TC", "TR", "ML", "MC", "MR", "BL", "BC", "BR"])
        self.cmb_fixed_anchor_text.setCurrentText("MC")
        
        # Random 모드 최소 거리
        self.spin_min_dist = QSpinBox()
        self.spin_min_dist.setRange(0, 2000)
        self.spin_min_dist.setValue(100)
        self.spin_min_dist.setSuffix("px")

        # ---------- image wm ----------
        self.chk_img_wm = QCheckBox("Enable Image Watermark")
        self.chk_img_wm.setChecked(True)
        
        # 멀티 워터마크 체크박스
        self.chk_multi_wm = QCheckBox("Multi Image Watermark")
        self.chk_multi_wm.setChecked(False)
        self.chk_multi_wm.setEnabled(True)
        
        self.spin_wm_count = QSpinBox()
        self.spin_wm_count.setRange(0, 100)
        self.spin_wm_count.setValue(5)
        
        self.spin_wm_opacity = QSpinBox()
        self.spin_wm_opacity.setRange(0, 100)
        self.spin_wm_opacity.setValue(100)
        self.spin_wm_opacity.setSuffix("%")
        
        self.spin_wm_scale = QSpinBox()
        self.spin_wm_scale.setRange(1, 500)
        self.spin_wm_scale.setValue(100)
        self.spin_wm_scale.setSuffix("%")
        
        # ---------- text wm ----------
        self.chk_text = QCheckBox("Enable Text Watermark")
        self.chk_text.setChecked(True)
        
        # 결합 모드 체크박스
        self.chk_combine = QCheckBox("Combine with Image")
        self.chk_combine.setChecked(False)
        self.chk_combine.setEnabled(True)
        
        self.txt_text = QTextEdit()
        self.txt_text.setPlainText("TEXT")
        self.txt_text.setMaximumHeight(90)
        
        self.cmb_font = QComboBox()
        self.cmb_font.setEditable(False)
        
        self.spin_text_size_pct = QDoubleSpinBox()
        self.spin_text_size_pct.setRange(1, 100)
        self.spin_text_size_pct.setDecimals(1)
        self.spin_text_size_pct.setSingleStep(0.2)
        self.spin_text_size_pct.setValue(3)
        self.spin_text_size_pct.setSuffix("%")
        
        self.spin_text_opacity = QSpinBox()
        self.spin_text_opacity.setRange(0, 100)
        self.spin_text_opacity.setValue(100)
        self.spin_text_opacity.setSuffix("%")
        
        self.chk_bold = QCheckBox("Bold")
        self.chk_italic = QCheckBox("Italic")
        self.chk_underline = QCheckBox("Underline")
        
        self.btn_text_color = ColorButton("Text Color", Rgb(255, 255, 255))
        
        # Text watermark 정렬
        self.cmb_text_align = QComboBox()
        self.cmb_text_align.addItems(["Left", "Center", "Right"])
        self.cmb_text_align.setCurrentText("Center")
        
        # Text watermark 배경
        self.chk_text_bg = QCheckBox("Background")
        self.chk_text_bg.setChecked(False)
        self.btn_text_bg_color = ColorButton("Background Color", Rgb(0, 0, 0))
        self.spin_text_bg_opacity = QSpinBox()
        self.spin_text_bg_opacity.setRange(0, 100)
        self.spin_text_bg_opacity.setValue(80)
        self.spin_text_bg_opacity.setSuffix("%")
        
        # 텍스트 개수 추가
        self.spin_text_count = QSpinBox()
        self.spin_text_count.setRange(1, 100)
        self.spin_text_count.setValue(5)
        self.spin_text_count.setToolTip("Number of text watermarks (not used in combine mode)")
        
        # ---------- metadata overlay ----------
        self.chk_meta = QCheckBox("Enable Metadata Overlay")
        self.chk_meta.setChecked(False)

        self.txt_meta_template = QTextEdit()
        self.txt_meta_template.setPlainText(
            "{manufactur} {body}\n"
            "{date}\n"
            "{dist} | ISO {iso} | {sec} | F/{f}"
        )

        self.cmb_meta_font = QComboBox()
        self.cmb_meta_font.setEditable(False)
        
        self.spin_meta_size_pct = QDoubleSpinBox()
        self.spin_meta_size_pct.setRange(1, 100)
        self.spin_meta_size_pct.setDecimals(1)
        self.spin_meta_size_pct.setSingleStep(0.2)
        self.spin_meta_size_pct.setValue(2)
        self.spin_meta_size_pct.setSuffix("%")
        
        self.spin_meta_opacity = QSpinBox()
        self.spin_meta_opacity.setRange(0, 100)
        self.spin_meta_opacity.setValue(100)
        self.spin_meta_opacity.setSuffix("%")
        
        self.cmb_meta_pos = QComboBox()
        self.cmb_meta_pos.addItems(["TL", "TR", "BL", "BR"])
        
        self.spin_meta_padding = QSpinBox()
        self.spin_meta_padding.setRange(0, 300)
        self.spin_meta_padding.setValue(18)
        self.spin_meta_padding.setSuffix("")
        
        self.btn_meta_color = ColorButton("Metadata Color", Rgb(255, 255, 255))
        
        # Metadata 정렬
        self.cmb_meta_align = QComboBox()
        self.cmb_meta_align.addItems(["Left", "Center", "Right"])
        self.cmb_meta_align.setCurrentText("Left")
        
        # Metadata 배경
        self.chk_meta_bg = QCheckBox("Background")
        self.chk_meta_bg.setChecked(False)
        self.btn_meta_bg_color = ColorButton("Background Color", Rgb(0, 0, 0))
        self.spin_meta_bg_opacity = QSpinBox()
        self.spin_meta_bg_opacity.setRange(0, 100)
        self.spin_meta_bg_opacity.setValue(80)
        self.spin_meta_bg_opacity.setSuffix("%")
        
        # Metadata 로고
        self.chk_meta_logo = QCheckBox("Logo")
        self.chk_meta_logo.setChecked(False)
        self.lbl_meta_logo_file = QLabel("")
        self.lbl_meta_logo_file.setStyleSheet("font-size: 9pt; color: gray;")
        self.cmb_meta_logo_pos = QComboBox()
        self.cmb_meta_logo_pos.addItems(["Left", "Right", "Top", "Bottom"])
        self.cmb_meta_logo_pos.setCurrentText("Left")

        # ========== Band options ==========
        self.chk_band = QCheckBox("Enable Band")
        self.chk_band.setChecked(False)
        
        self.radio_band_inside = QRadioButton("Inside")
        self.radio_band_outside = QRadioButton("Outside")
        self.radio_band_inside.setChecked(True)
        
        self.band_position_group = QButtonGroup(self)
        self.band_position_group.addButton(self.radio_band_inside, 1)
        self.band_position_group.addButton(self.radio_band_outside, 2)
        
        self.spin_band_size = QSpinBox()
        self.spin_band_size.setRange(1, 500)
        self.spin_band_size.setValue(50)
        
        self.spin_band_opacity = QSpinBox()
        self.spin_band_opacity.setRange(0, 100)
        self.spin_band_opacity.setValue(100)
        self.spin_band_opacity.setSuffix("%")        

        self.btn_band_color = ColorButton("Band Color", Rgb(0, 0, 0))
        
        self.chk_band_top = QCheckBox("Top")
        self.chk_band_top.setChecked(False)
        
        self.chk_band_bottom = QCheckBox("Bottom")
        self.chk_band_bottom.setChecked(False)
        
        #========== Output 섹션 ==========
        grp_output = QGroupBox("Output Options")
        lay_output = QVBoxLayout(grp_output)
        
        ## 첫째 줄: 저장 포맷
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Format"))
        self.cmb_format = QComboBox()
        self.cmb_format.addItems(["JPG", "PNG", "WEBP"])
        self.cmb_format.setCurrentText("JPG")
        row1.addWidget(self.cmb_format)
        row1.addStretch(1)
        lay_output.addLayout(row1)

        self.cmb_exif = QComboBox()
        self.cmb_exif.addItems(["keep_all", "keep_date_only", "drop_all"])
        self.cmb_exif.setCurrentText("keep_all")
        self.cmb_exif.setMinimumWidth(120)

        # 둘째 줄: 저장 품질, 리사이즈
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Quality"))
        self.spin_quality = QSpinBox()
        self.spin_quality.setRange(1, 100)
        self.spin_quality.setValue(90)
        self.spin_quality.setSuffix("%")
        row2.addWidget(self.spin_quality)
        row2.addSpacing(20)
        row2.addWidget(QLabel("Resize Width"))
        self.spin_resize_width = QSpinBox()
        self.spin_resize_width.setRange(0, 9999)
        self.spin_resize_width.setValue(0)
        self.spin_resize_width.setSpecialValueText("Original")
        self.spin_resize_width.setSuffix("px")
        row2.addWidget(self.spin_resize_width)
        row2.addStretch(1)
        lay_output.addLayout(row2)
        
        # 셋째 줄: 덮어쓰기, 저장 위치
        row3 = QHBoxLayout()
        self.chk_overwrite = QCheckBox("Overwrite")
        self.chk_overwrite.setChecked(False)
        row3.addWidget(self.chk_overwrite)
        row3.addSpacing(20)
        self.radio_out_original = QRadioButton("Save to /output")
        self.radio_out_custom = QRadioButton("Custom Location")
        self.radio_out_original.setChecked(True)
        row3.addWidget(self.radio_out_original)
        row3.addWidget(self.radio_out_custom)
        row3.addStretch(1)
        lay_output.addLayout(row3)
        
        # 넷째 줄: 커스텀 위치
        row4 = QHBoxLayout()
        row4.addWidget(QLabel("Output Folder"))
        self.txt_out_dir = QLineEdit()
        self.txt_out_dir.setEnabled(False)
        row4.addWidget(self.txt_out_dir)
        self.btn_out_dir = QPushButton("찾아Browse보기")
        self.btn_out_dir.setEnabled(False)
        row4.addWidget(self.btn_out_dir)
        lay_output.addLayout(row4)
        
        self._build_ui()
        self._wire()


    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)

        # ========== Placement mode ==========
        gb_placement = QGroupBox("Placement Mode Options")
        placement_lay = QVBoxLayout(gb_placement)

        # row 0: mode 라디오 버튼 (균등 배치)
        radio_lay = QHBoxLayout()
        radio_lay.setSpacing(10)
        radio_lay.addWidget(self.radio_placement_random, stretch=1)
        radio_lay.addWidget(self.radio_placement_fixed, stretch=1)
        radio_lay.addWidget(self.radio_placement_manual, stretch=1)
        placement_lay.addLayout(radio_lay)

        # row 1: 3개 옵션 그리드 배치
        grid = QGridLayout()
        grid.setContentsMargins(0, 5, 0, 0)
        grid.setHorizontalSpacing(10)

        # 컬럼 균등 배치
        grid.setColumnStretch(0, 0)  # 라벨
        grid.setColumnStretch(1, 1)  # 위젯 (확장)
        grid.setColumnStretch(2, 0)  # 라벨
        grid.setColumnStretch(3, 1)  # 위젯 (확장)
        grid.setColumnStretch(4, 0)  # 라벨
        grid.setColumnStretch(5, 1)  # 위젯 (확장)

        # 최소 거리
        grid.addWidget(QLabel("Min Distance"), 0, 0)
        grid.addWidget(self.spin_min_dist, 0, 1)

        # 이미지 앵커
        grid.addWidget(QLabel("Image Anchor"), 0, 2)
        grid.addWidget(self.cmb_fixed_anchor_img, 0, 3)

        # 텍스트 앵커
        grid.addWidget(QLabel("Text Anchor"), 0, 4)
        grid.addWidget(self.cmb_fixed_anchor_text, 0, 5)

        placement_lay.addLayout(grid)

        # ========== Image watermark ==========
        gb_img = QGroupBox("Image Watermark Options")
        g1 = QGridLayout(gb_img)
        
        # row 0: 활성화 + 멀티
        enable_row = QWidget()
        enable_lay = QHBoxLayout(enable_row)
        enable_lay.setContentsMargins(0, 0, 0, 0)
        enable_lay.addWidget(self.chk_img_wm)
        enable_lay.addWidget(self.chk_multi_wm)
        enable_lay.addStretch(1)
        g1.addWidget(enable_row, 0, 0, 1, 3)
        
        # row 1: Count + Opacity + Scale (균등 분배)
        g1.addWidget(self._h_labeled("Count", self.spin_wm_count), 1, 0)
        g1.addWidget(self._h_labeled("Opacity", self.spin_wm_opacity), 1, 1)
        g1.addWidget(self._h_labeled("Scale %", self.spin_wm_scale), 1, 2)
        
        self.spin_wm_count.setFixedWidth(93)
        self.spin_wm_opacity.setFixedWidth(93)
        self.spin_wm_scale.setFixedWidth(93)
        
        g1.setHorizontalSpacing(30)
        g1.setColumnStretch(0, 1)
        g1.setColumnStretch(1, 1)
        g1.setColumnStretch(2, 1)

        self.img_wm_widgets = [
            self.chk_multi_wm,
            self.spin_wm_count,
            self.spin_wm_opacity,
            self.spin_wm_scale,
        ]
                
        # ========== Text watermark ==========
        gb_txt = QGroupBox("Text Watermark Options")
        g2 = QGridLayout(gb_txt)

        # row 0: 활성화 + 결합 모드 + 개수 (그대로 유지)
        row0_w = QWidget()
        row0_lay = QHBoxLayout(row0_w)
        row0_lay.setContentsMargins(0, 0, 0, 0)
        row0_lay.addWidget(self.chk_text)
        row0_lay.addWidget(self.chk_combine)
        row0_lay.addSpacing(60)
        row0_lay.addWidget(QLabel("Count"))
        row0_lay.addWidget(self.spin_text_count)
        self.spin_text_count.setFixedWidth(90)
        row0_lay.addStretch(1)
        g2.addWidget(row0_w, 0, 0, 1, 4)

        # row 1: Text 입력 박스 (그대로 유지)
        g2.addWidget(self.txt_text, 1, 0, 1, 4)

        # -------- row 2 : 폰트 + 폰트 사이즈 --------
        row2_w = QWidget()
        row2_lay = QHBoxLayout(row2_w)
        row2_lay.setContentsMargins(0, 0, 0, 0)
        row2_lay.setSpacing(6)

        # ---- 왼쪽 세트: 폰트 ----
        row2_lay.addWidget(QLabel("Font"))
        row2_lay.addWidget(self.cmb_font)
        self.cmb_font.setFixedWidth(200)
        row2_lay.addSpacing(100)
        # ---- 오른쪽 세트: 폰트 사이즈 ----
        row2_lay.addWidget(QLabel("Font Size"))
        row2_lay.addWidget(self.spin_text_size_pct)
        self.spin_text_size_pct.setFixedWidth(97)

        row2_lay.addStretch(1)
        g2.addWidget(row2_w, 2, 0, 1, 4)    

        # row 3: Style (왼쪽) + Color + Opacity (오른쪽 정렬)
        style_w = QWidget()
        style_lay = QHBoxLayout(style_w)
        style_lay.setContentsMargins(0, 0, 0, 0)
        style_lay.addWidget(self.chk_bold)
        style_lay.addWidget(self.chk_italic)
        style_lay.addWidget(self.chk_underline)
        self.chk_bold.setFixedWidth(70)
        self.chk_italic.setFixedWidth(70)
        self.chk_underline.setFixedWidth(70)
        style_lay.addStretch(1)
        g2.addWidget(style_w, 3, 0, 1, 2)

        # 오른쪽 정렬: Color + Opacity
        right_w = QWidget()
        right_lay = QHBoxLayout(right_w)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(4)
        right_lay.addStretch(1)
        #right_lay.addWidget(QLabel("Color"))
        right_lay.addWidget(self.btn_text_color)
        self.btn_text_color.setFixedWidth(60)
        right_lay.addSpacing(10)
        right_lay.addWidget(QLabel("Opacity"))
        right_lay.addWidget(self.spin_text_opacity)
        g2.addWidget(right_w, 3, 2, 1, 2)

        # row 4: Align (왼쪽) + Background + Opacity (오른쪽 정렬)
        g2.addWidget(self._h_labeled("Align", self.cmb_text_align), 4, 0)

        # 오른쪽 정렬: Background + Opacity
        bg_w = QWidget()
        bg_lay = QHBoxLayout(bg_w)
        bg_lay.setContentsMargins(0, 0, 0, 0)
        bg_lay.setSpacing(4)
        bg_lay.addStretch(1)
        bg_lay.addWidget(self.chk_text_bg)
        bg_lay.addWidget(self.btn_text_bg_color)
        self.btn_text_bg_color.setFixedWidth(60)
        bg_lay.addSpacing(10)
        bg_lay.addWidget(QLabel("Opacity"))
        bg_lay.addWidget(self.spin_text_bg_opacity)
        g2.addWidget(bg_w, 4, 1, 1, 3)

        g2.setRowStretch(1, 1)
        g2.setColumnStretch(0, 1)
        g2.setColumnStretch(1, 1)
        g2.setColumnStretch(2, 1)
        g2.setColumnStretch(3, 1)

        self.text_widgets = [
            self.chk_combine,
            self.spin_text_count,
            self.txt_text,
            self.cmb_font,
            self.spin_text_size_pct,
            self.chk_bold,
            self.chk_italic,
            self.chk_underline,
            self.cmb_text_align,
            self.btn_text_color,
            self.spin_text_opacity,
            self.chk_text_bg,
            self.btn_text_bg_color,
            self.spin_text_bg_opacity,
        ]

        # ========== Metadata overlay ==========
        gb_meta = QGroupBox("Metadata Overlay Options")
        g3 = QGridLayout(gb_meta)

        # row 0: 활성화 + 로고 파일명 (왼쪽) + 로고 활성화 (오른쪽) - 그대로 유지
        row0_w = QWidget()
        row0_lay = QHBoxLayout(row0_w)
        row0_lay.setContentsMargins(0, 0, 0, 0)
        row0_lay.addWidget(self.chk_meta)
        row0_lay.addWidget(self.lbl_meta_logo_file)
        row0_lay.addStretch(1)
        row0_lay.addWidget(self.chk_meta_logo)
        row0_lay.addWidget(QLabel("Position"))
        row0_lay.addWidget(self.cmb_meta_logo_pos)
        g3.addWidget(row0_w, 0, 0, 1, 4)

        # row 1: Template 입력 박스 - 그대로 유지
        g3.addWidget(self.txt_meta_template, 1, 0, 1, 4)

        # -------- row 2 : 메타 폰트 + 폰트 사이즈  --------
        row2_w = QWidget()
        row2_lay = QHBoxLayout(row2_w)
        row2_lay.setContentsMargins(0, 0, 0, 0)
        row2_lay.setSpacing(6)  

        # ---- 왼쪽 세트: 메타 폰트 ----
        row2_lay.addWidget(QLabel("Font"))
        row2_lay.addWidget(self.cmb_meta_font)
        self.cmb_meta_font.setFixedWidth(200)

        # 세트 사이 간격
        row2_lay.addSpacing(100)   

        # ---- 오른쪽 세트: 폰트 사이즈 ----
        row2_lay.addWidget(QLabel("Font Size"))
        row2_lay.addWidget(self.spin_meta_size_pct)
        self.spin_meta_size_pct.setFixedWidth(97)

        # 오른쪽 여백 처리
        row2_lay.addStretch(1)
        g3.addWidget(row2_w, 2, 0, 1, 4)   # 행 전체 사용

        # row 3: Position + Padding (왼쪽) + Color + Opacity (오른쪽 정렬)
        g3.addWidget(self._h_labeled("Position", self.cmb_meta_pos), 3, 0)
        self.cmb_meta_pos.setFixedWidth(80)

        g3.addWidget(self._h_labeled("Padding", self.spin_meta_padding), 3, 1)
        self.spin_meta_padding.setFixedWidth(80)

        # 오른쪽 정렬: Color + Opacity
        right_w = QWidget()
        right_lay = QHBoxLayout(right_w)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(4)
        right_lay.addStretch(1)
        right_lay.addWidget(QLabel(""))
        right_lay.addWidget(self.btn_meta_color)
        self.btn_meta_color.setFixedWidth(60)

        right_lay.addSpacing(10)
        right_lay.addWidget(QLabel("Opacity"))
        right_lay.addWidget(self.spin_meta_opacity)
        g3.addWidget(right_w, 3, 2, 1, 2)

        # row 4: Align (왼쪽) + Background + Opacity (오른쪽 정렬)
        g3.addWidget(self._h_labeled("Align", self.cmb_meta_align), 4, 0)

        # 오른쪽 정렬: Background + Opacity
        bg_w = QWidget()
        bg_lay = QHBoxLayout(bg_w)
        bg_lay.setContentsMargins(0, 0, 0, 0)
        bg_lay.setSpacing(4)
        bg_lay.addStretch(1)
        bg_lay.addWidget(self.chk_meta_bg)
        bg_lay.addWidget(self.btn_meta_bg_color)
        self.btn_meta_bg_color.setFixedWidth(60)

        bg_lay.addSpacing(10)
        bg_lay.addWidget(QLabel("Opacity"))
        bg_lay.addWidget(self.spin_meta_bg_opacity)
        g3.addWidget(bg_w, 4, 1, 1, 3)

        g3.setColumnStretch(0, 1)
        g3.setColumnStretch(1, 1)
        g3.setColumnStretch(2, 1)
        g3.setColumnStretch(3, 1)

        self.meta_widgets = [
            self.lbl_meta_logo_file,
            self.chk_meta_logo,
            self.cmb_meta_logo_pos,
            self.txt_meta_template,
            self.cmb_meta_font,
            self.spin_meta_size_pct,
            self.cmb_meta_pos,
            self.spin_meta_padding,
            self.cmb_meta_align,
            self.btn_meta_color,
            self.spin_meta_opacity,
            self.chk_meta_bg,
            self.btn_meta_bg_color,
            self.spin_meta_bg_opacity,
        ]

        # ========== Band ==========
        gb_band = QGroupBox("Band Options")
        g_band = QGridLayout(gb_band)
        
        # row 0: 활성화 + 위치 (왼쪽) + Apply to (오른쪽)
        row0_w = QWidget()
        row0_lay = QHBoxLayout(row0_w)
        row0_lay.setContentsMargins(0, 0, 0, 0)
        row0_lay.addWidget(self.chk_band)
        self.chk_band.setFixedWidth(120)

        row0_lay.addWidget(self.radio_band_inside)
        self.radio_band_inside.setFixedWidth(80)
        row0_lay.addWidget(self.radio_band_outside)
        row0_lay.addStretch(1)
        row0_lay.addWidget(QLabel("Apply"))
        row0_lay.addWidget(self.chk_band_top)
        row0_lay.addWidget(self.chk_band_bottom)
        g_band.addWidget(row0_w, 0, 0, 1, 3)

        # -------- row 1 : Size + Opacity + Color (통일된 HBox 패턴) --------
        row1_w = QWidget()
        row1_lay = QHBoxLayout(row1_w)
        row1_lay.setContentsMargins(0, 0, 0, 0)
        row1_lay.setSpacing(6)  

        # ---- 세트 1 : 크기 ----
        row1_lay.addWidget(QLabel("Size"))
        row1_lay.addWidget(self.spin_band_size)
        self.spin_band_size.setFixedWidth(100)
        row1_lay.addSpacing(40)  

        # ---- 세트 2 : 투명도 ----
        row1_lay.addWidget(QLabel("Opacity"))
        row1_lay.addWidget(self.spin_band_opacity)
        self.spin_band_opacity.setFixedWidth(100)
        row1_lay.addSpacing(40) 

        # ---- 세트 3 : 색상 ----
        row1_lay.addWidget(QLabel("Color"))
        row1_lay.addWidget(self.btn_band_color)
        self.btn_band_color.setFixedWidth(80)

        row1_lay.addStretch(1)
        g_band.addWidget(row1_w, 1, 0, 1, 3)

        self.band_widgets = [
            self.radio_band_inside,
            self.radio_band_outside,
            self.chk_band_top,
            self.chk_band_bottom,
            self.spin_band_size,
            self.spin_band_opacity,
            self.btn_band_color,
        ]

        # ========== Output ==========        
        gb_out = QGroupBox("Output Options")
        g7 = QGridLayout(gb_out)
        g7.setHorizontalSpacing(10)
        g7.setVerticalSpacing(5)
        g7.setColumnStretch(0, 0)  # 라벨 컬럼
        g7.setColumnStretch(1, 1)  # 첫 번째 위젯 컬럼
        g7.setColumnStretch(2, 0)  # 두 번째 라벨 컬럼
        g7.setColumnStretch(3, 1)  # 두 번째 위젯 컬럼

        # row 0 : 포맷 + EXIF
        row0_w = QWidget()
        row0_lay = QHBoxLayout(row0_w)
        row0_lay.setContentsMargins(0, 0, 0, 0)
        row0_lay.setSpacing(6)    

        # 세트 1: 포맷
        row0_lay.addWidget(QLabel("Format"))
        row0_lay.addWidget(self.cmb_format)
        self.cmb_format.setMinimumWidth(120)

        row0_lay.addSpacing(108)   

        # 세트 2: EXIF
        row0_lay.addWidget(QLabel("EXIF"))
        row0_lay.addWidget(self.cmb_exif)
        self.cmb_exif.setMinimumWidth(120)

        self.cmb_format.setMinimumWidth(150)
        self.cmb_exif.setMinimumWidth(145)

        row0_lay.addStretch(1)   
        g7.addWidget(row0_w, 0, 0, 1, 4)

        # row 1 : 품질 + 리사이즈
        row1_w = QWidget()
        row1_lay = QHBoxLayout(row1_w)
        row1_lay.setContentsMargins(0, 0, 0, 0)
        row1_lay.setSpacing(6)

        # 세트 1: 품질
        row1_lay.addWidget(QLabel("Quality"))
        row1_lay.addWidget(self.spin_quality)
        self.spin_quality.setMinimumWidth(80)

        row1_lay.addSpacing(6)


        self.lbl_resize = ClickableLabel("Resize (Original: 0px)")
        self.lbl_resize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_resize.setToolTip("Double-click: Reset to original size")
        self.lbl_resize.doubleClicked.connect(lambda: self.spin_resize_width.setValue(0))

        self.lbl_resize.setStyleSheet("""
            QLabel {
                color: #2196F3;
                padding: 2px;
            }
            QLabel:hover {
                color: #1976D2;
                background: #E3F2FD;
            }
        """)

        row1_lay.addWidget(self.lbl_resize)
        row1_lay.addWidget(self.spin_resize_width) 
        self.spin_resize_width.setMinimumWidth(100)

        self.spin_quality.setMinimumWidth(150)
        self.spin_resize_width.setMinimumWidth(145)

        row1_lay.addStretch(1)
        g7.addWidget(row1_w, 1, 0, 1, 4)

        # row 2: Overwrite + 저장 위치 라디오 (셋째줄)
        row2_w = QWidget()
        row2_lay = QHBoxLayout(row2_w)
        row2_lay.setContentsMargins(0, 0, 0, 0)
        row2_lay.setSpacing(5)
        row2_lay.addWidget(self.chk_overwrite)
        row2_lay.addSpacing(120)
        row2_lay.addWidget(self.radio_out_original)
        row2_lay.addSpacing(20)
        row2_lay.addWidget(self.radio_out_custom)
        row2_lay.addStretch(1)
        g7.addWidget(row2_w, 2, 0, 1, 4)  # 4개 컬럼 전체 차지

        # row 3: Custom directory (넷째줄)
        g7.addWidget(QLabel("Custom Folder"), 3, 0)
        out_w = QWidget()
        out_row = QHBoxLayout(out_w)
        out_row.setContentsMargins(0, 0, 0, 0)
        out_row.setSpacing(5)
        out_row.addWidget(self.txt_out_dir, 1)
        out_row.addWidget(self.btn_out_dir)
        g7.addWidget(out_w, 3, 1, 1, 3)  # 3개 컬럼 차지 (1, 2, 3)

        # ---- compose ----
        root.addWidget(gb_placement) 
        root.addWidget(gb_img)
        root.addWidget(gb_txt)
        root.addWidget(gb_meta)
        root.addWidget(gb_band)
        root.addWidget(gb_out)
        root.addStretch(1)


    # ========== wiring ----------
    def _wire(self) -> None:
        """모든 위젯 시그널 연결 및 활성화/비활성화 로직"""
        
        # ---------- 공통 changed emitter ----------
        def fire() -> None:
            """변경 시그널 방출"""
            self.changed.emit()

        # ---------- Output 디렉터리 ----------
        def browse_out_dir() -> None:
            """출력 폴더 선택 다이얼로그"""
            d = QFileDialog.getExistingDirectory(self, "Select output directory")
            if d:
                self.txt_out_dir.setText(d)
                fire()

        def on_out_location_changed() -> None:
            """저장 위치 변경 (원본/커스텀 토글)"""
            is_custom = self.radio_out_custom.isChecked()
            self.txt_out_dir.setEnabled(is_custom)
            self.btn_out_dir.setEnabled(is_custom)
            fire()

        # ---------- Image WM enable/disable ----------
        def on_img_wm_enabled_changed() -> None:
            """이미지 WM 활성화/비활성화 토글"""
            enabled = self.chk_img_wm.isChecked()
            for widget in self.img_wm_widgets:
                widget.setEnabled(enabled)
            fire()

        # ---------- Text WM enable/disable ----------
        def on_text_enabled_changed() -> None:
            """텍스트 WM 활성화/비활성화 토글"""
            enabled = self.chk_text.isChecked()
            for widget in self.text_widgets:
                widget.setEnabled(enabled)
            fire()

        # ---------- Metadata enable/disable ----------
        def on_meta_enabled_changed() -> None:
            """메타데이터 오버레이 활성화/비활성화 토글"""
            enabled = self.chk_meta.isChecked()
            for widget in self.meta_widgets:
                widget.setEnabled(enabled)
            fire()

        # ---------- Band enable/disable ----------
        def on_band_enabled_changed() -> None:
            """밴드 활성화/비활성화 토글"""
            enabled = self.chk_band.isChecked()
            for widget in self.band_widgets:
                widget.setEnabled(enabled)
            fire()

        # ---------- Placement mode 토글 ----------
        def on_placement_mode_changed() -> None:
            is_fixed = self.radio_placement_fixed.isChecked()
            is_random = self.radio_placement_random.isChecked()
            self.cmb_fixed_anchor_img.setEnabled(is_fixed)
            self.cmb_fixed_anchor_text.setEnabled(is_fixed)
            self.spin_min_dist.setEnabled(is_random)  # Random 모드에서만 활성화
            fire()

        # ========== 1. Output 연결 ==========
        self.btn_out_dir.clicked.connect(browse_out_dir)
        self.radio_out_original.toggled.connect(on_out_location_changed)
        self.radio_out_custom.toggled.connect(on_out_location_changed)

        # ========== 2. Placement mode 연결 ==========
        self.radio_placement_random.toggled.connect(on_placement_mode_changed)
        self.radio_placement_fixed.toggled.connect(on_placement_mode_changed)
        self.radio_placement_manual.toggled.connect(on_placement_mode_changed)
        self.cmb_fixed_anchor_img.currentIndexChanged.connect(fire)
        self.cmb_fixed_anchor_text.currentIndexChanged.connect(fire)
        self.spin_min_dist.valueChanged.connect(fire)

        # ========== 3. Image WM 연결 ==========
        self.chk_img_wm.checkStateChanged.connect(on_img_wm_enabled_changed)
        self.chk_multi_wm.checkStateChanged.connect(fire)
        self.spin_wm_count.valueChanged.connect(fire)
        self.spin_wm_opacity.valueChanged.connect(fire)
        self.spin_wm_scale.valueChanged.connect(fire)

        # ========== 4. Text WM 연결 ==========
        self.chk_text.checkStateChanged.connect(on_text_enabled_changed)
        self.chk_combine.checkStateChanged.connect(fire)
        self.spin_text_count.valueChanged.connect(fire)
        self.txt_text.textChanged.connect(fire)
        self.cmb_font.currentIndexChanged.connect(fire)
        self.spin_text_size_pct.valueChanged.connect(fire)
        self.spin_text_opacity.valueChanged.connect(fire)
        self.chk_bold.checkStateChanged.connect(fire)
        self.chk_italic.checkStateChanged.connect(fire)
        self.chk_underline.checkStateChanged.connect(fire)
        self.btn_text_color.color_changed.connect(fire)
        self.cmb_text_align.currentIndexChanged.connect(fire)
        self.chk_text_bg.checkStateChanged.connect(fire)
        self.btn_text_bg_color.color_changed.connect(fire)
        self.spin_text_bg_opacity.valueChanged.connect(fire)

        # ========== 5. Metadata 연결 ==========
        self.chk_meta.checkStateChanged.connect(on_meta_enabled_changed)
        self.lbl_meta_logo_file  # 읽기 전용, 연결 X
        self.chk_meta_logo.checkStateChanged.connect(fire)
        self.cmb_meta_logo_pos.currentIndexChanged.connect(fire)
        self.txt_meta_template.textChanged.connect(fire)
        self.cmb_meta_font.currentIndexChanged.connect(fire)
        self.spin_meta_size_pct.valueChanged.connect(fire)
        self.spin_meta_opacity.valueChanged.connect(fire)
        self.cmb_meta_pos.currentIndexChanged.connect(fire)
        self.spin_meta_padding.valueChanged.connect(fire)
        self.btn_meta_color.color_changed.connect(fire)
        self.cmb_meta_align.currentIndexChanged.connect(fire)
        self.chk_meta_bg.checkStateChanged.connect(fire)
        self.btn_meta_bg_color.color_changed.connect(fire)
        self.spin_meta_bg_opacity.valueChanged.connect(fire)

        # ========== 6. Band 연결 ==========
        self.chk_band.checkStateChanged.connect(on_band_enabled_changed)
        self.radio_band_inside.toggled.connect(fire)
        self.radio_band_outside.toggled.connect(fire)
        self.spin_band_size.valueChanged.connect(fire)
        self.spin_band_opacity.valueChanged.connect(fire)
        self.btn_band_color.color_changed.connect(fire)
        self.chk_band_top.checkStateChanged.connect(fire)
        self.chk_band_bottom.checkStateChanged.connect(fire)

        # ========== 7. Output 옵션 연결 ==========
        self.cmb_format.currentIndexChanged.connect(fire)
        self.cmb_exif.currentIndexChanged.connect(fire)
        self.spin_quality.valueChanged.connect(fire)
        self.chk_overwrite.checkStateChanged.connect(fire)
        self.spin_resize_width.valueChanged.connect(fire)

        # ========== 초기 상태 설정 ==========
        # on_img_wm_enabled_changed()
        # on_text_enabled_changed()
        # on_meta_enabled_changed()
        # on_band_enabled_changed()
        # on_placement_mode_changed()
        # on_out_location_changed()

        self.blockSignals(True)
        on_img_wm_enabled_changed()
        on_text_enabled_changed()
        on_meta_enabled_changed()
        on_band_enabled_changed()
        on_placement_mode_changed()
        on_out_location_changed()
        self.blockSignals(False)


    # ---------- 외부에서 읽는 값 (getter류) ----------

    def placement_mode(self) -> str:
        """Random / Fixed / Manual"""
        if self.radio_placement_random.isChecked():
            return "random"
        elif self.radio_placement_fixed.isChecked():
            return "fixed"
        else:
            return "manual"


    def fixed_anchor_img(self) -> str:
        """Fixed 모드 이미지 워터마크 앵커"""
        return self.cmb_fixed_anchor_img.currentText()


    def fixed_anchor_text(self) -> str:
        """Fixed 모드 텍스트 워터마크 앵커"""
        return self.cmb_fixed_anchor_text.currentText()


    def min_distance(self) -> int:
        """Random 모드 최소 거리"""
        return self.spin_min_dist.value()


    def batch_mode(self) -> str:
        """항상 auto 모드 반환 (use_preview 옵션 제거됨)"""
        return "auto"


    def band_position(self) -> str:
        return "inside" if self.radio_band_inside.isChecked() else "outside"


    def output_location_mode(self) -> str:
        """원본위치 or 커스텀"""
        return "original" if self.radio_out_original.isChecked() else "custom"


    # ---------- 외부에서 설정하는 값 (setter류) ----------

    def set_font_items(self, font_keys: list[str]) -> None:
        self.cmb_font.clear()
        self.cmb_meta_font.clear()
        self.cmb_font.addItems(font_keys)
        self.cmb_meta_font.addItems(font_keys)


    def set_placement_mode(self, mode: str) -> None:
        if mode == "random":
            self.radio_placement_random.setChecked(True)
        elif mode == "fixed":
            self.radio_placement_fixed.setChecked(True)
        elif mode == "manual":
            self.radio_placement_manual.setChecked(True)


    def set_min_distance(self, value: int) -> None:
        """Min distance 값 설정"""
        self.spin_min_dist.setValue(value)


    # def _on_output_location_changed(self) -> None:
    #     """저장 위치 라디오 버튼 변경 시"""
    #     custom = self.radio_out_custom.isChecked()
    #     self.txt_out_dir.setEnabled(custom)
    #     self.btn_out_dir.setEnabled(custom)


    def _h_labeled(self, label: str, widget: QWidget) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(label))
        lay.addWidget(widget)
        return w


