# domian/config.py

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional
from domain.entities import Rgb


# ========================================
# 1. Watermark 설정
# ========================================

@dataclass(frozen=True)
class TextSpec:
    enabled: bool = True
    text: str = "WATERMARK"
    font_key: str = ""
    size_pct: float = 3.0
    opacity: int = 100
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: Rgb = Rgb(255, 255, 255)
    combine_with_image: bool = False  # 이미지+텍스트 결합 모드
    align: str = "center"  # "left" | "center" | "right"
    bg_enabled: bool = False  # 배경 활성화
    bg_color: Rgb = Rgb(0, 0, 0)  # 배경색
    bg_opacity: int = 255  # 배경 투명도 (0-255) 기본 100
    count: int = 1  # 텍스트 개수


@dataclass(frozen=True)
class ImageWatermarkSpec:
    enabled: bool
    use_multi: bool
    count: int
    opacity: int
    scale_pct: int


# ========================================
# 2. Overlay 설정
# ========================================

@dataclass(frozen=True)
class MetaOverlaySpec:
    enabled: bool
    template: str
    font_key: str
    size_pct: float
    opacity: int
    bold: bool
    italic: bool
    underline: bool
    color: Rgb
    pos: str
    padding_px: int = 18
    align: str = "left"  
    bg_enabled: bool = False 
    bg_color: Rgb = Rgb(0, 0, 0)  
    bg_opacity: int = 255  
    bg_padding_px: int = 12  
    bg_radius: int = 0  
    logo_enabled: bool = False
    logo_path: str = ""
    logo_position: str = "left"


@dataclass(frozen=True)
class BandSpec:
    enabled: bool = False
    position: str = "inside"  # "inside" | "outside"
    size_px: int = 50  # 밴드 높이 (픽셀)
    opacity: int = 255  # 투명도 (0-255) 기본 100
    color: Rgb = Rgb(0, 0, 0)  # 밴드 색상
    top_enabled: bool = True  # 상단 밴드 활성화
    bottom_enabled: bool = True  # 하단 밴드 활성화


# ========================================
# 3. 작업 설정
# ========================================

@dataclass(frozen=True)
class ExifSpec:
    mode: str
    custom_keep_keys: Optional[List[str]] = None


@dataclass(frozen=True)
class OutputSpec:
    format: str
    quality: int
    overwrite: bool
    output_dir: Optional[str]
    resize_width: int = 0  # 0 = 원본 크기


@dataclass(frozen=True)
class PreviewSpec:
    movable: bool = True
    min_distance_px: int = 0
    placement_mode: str = "random"  # "random" | "fixed" | "manual"
    fixed_anchor_img: str = "MC"    # 이미지 워터마크 고정 위치 (TL/TC/TR/ML/MC/MR/BL/BC/BR)
    fixed_anchor_text: str = "MC"   # 텍스트 워터마크 고정 위치 (TL/TC/TR/ML/MC/MR/BL/BC/BR)


@dataclass(frozen=True)
class JobConfig:
    input_paths: List[str]
    watermark_paths: List[str]
    active_wm_path: Optional[str]
    meta_logo_path: Optional[str]
    image_wm: ImageWatermarkSpec
    text_wm: TextSpec
    meta: MetaOverlaySpec
    band: BandSpec
    exif: ExifSpec
    output: OutputSpec
    preview: PreviewSpec
    batch_placement_mode: str = "auto"


def opacity_to_alpha(opacity_pct: int) -> int:
    """
    UI 퍼센트(0-100) → Alpha(0-255) 변환
    
    Args:
        opacity_pct: 0-100 범위의 불투명도 퍼센트
    
    Returns:
        0-255 범위의 알파 값
    
    Examples:
        >>> opacity_to_alpha(0)
        0
        >>> opacity_to_alpha(50)
        127
        >>> opacity_to_alpha(100)
        255
    """
    from infra.image_utils import clamp_int
    clamped = clamp_int(opacity_pct, 0, 100)
    return int(clamped * 255 / 100)


def alpha_to_opacity(alpha: int) -> int:
    """
    Alpha(0-255) → UI 퍼센트(0-100) 변환
    
    Args:
        alpha: 0-255 범위의 알파 값
    
    Returns:
        0-100 범위의 불투명도 퍼센트
    
    Examples:
        >>> alpha_to_opacity(0)
        0
        >>> alpha_to_opacity(127)
        49
        >>> alpha_to_opacity(255)
        100
    """
    from infra.image_utils import clamp_int
    clamped = clamp_int(alpha, 0, 255)
    return int(clamped * 100 / 255)    