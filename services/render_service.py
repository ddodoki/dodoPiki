# services/render_service.py

from __future__ import annotations

import random
import traceback
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple, cast

from PIL import Image, ImageFont

from domain.config import JobConfig
from domain.debug import debug_print, error_print, info_print, warning_print
from domain.entities import OverlayKind, OverlayPlacement, OverlayRect
from domain.errors import RenderError
from services.band_render import apply_band, get_band_offset
from infra.image_utils import alpha_composite_at, apply_exif_orientation, apply_opacity, clamp_int
from services.placement_service import PlacementRequest, place_with_min_distance
from services.text_render import (
    compute_font_px_for_image,
    load_font_from_bytes,
    multiline_spacing_default,
    normalize_text_from_entry,
    render_multiline_stamp_center,
)
from services.metadata_overlay import _extract_meta_tokens, _apply_template


@dataclass(frozen=True)
class RenderAssets:
    font_bytes_map: Dict[str, bytes]
    wm_images_rgba: List[Image.Image]


# ========================================
# 헬퍼 함수들 (기존 유지)
# ========================================

def _load_wm_images(paths: Sequence[str]) -> List[Image.Image]:
    out: List[Image.Image] = []
    for p in paths:
        try:
            im = Image.open(p)
            im = apply_exif_orientation(im)
            out.append(im.convert("RGBA"))
        except Exception:
            err = traceback.format_exc()
            error_print(f"Failed to load watermark: {p}")
            error_print(err)
            continue
    return out


def _make_text_stamp(
    *,
    font_bytes_map: Dict[str, bytes],
    canvas_w: int,
    canvas_h: int,
    cfg: JobConfig,
) -> Optional[Image.Image]:
    spec = cfg.text_wm
    text_raw = normalize_text_from_entry(spec.text or "")
    if (not spec.enabled) or (not text_raw.strip()):
        return None

    # 폰트 키 검증
    font_key = spec.font_key
    if not font_key or font_key not in font_bytes_map:
        if font_key:
            warning_print(f"Font '{font_key}' not found, using fallback")
        
        if font_bytes_map:
            font_key = list(font_bytes_map.keys())[0]
            info_print(f"Using fallback font: {font_key}")
        else:
            warning_print("No fonts available, skipping text watermark")
            return None
    
    font_bytes = font_bytes_map[font_key]
    font_px = compute_font_px_for_image(canvas_w, canvas_h, float(spec.size_pct))

    try:
        font = load_font_from_bytes(font_bytes, size=font_px)
    except Exception as exc:
        raise RenderError(f"Font load failed: {exc!r}") from exc

    debug_print(f"[DEBUG _make_text_stamp] spec.color: r={spec.color.r}, g={spec.color.g}, b={spec.color.b}")
    debug_print(f"[DEBUG _make_text_stamp] spec.opacity: {spec.opacity}")

    spacing = multiline_spacing_default(font_px)
    fill = spec.color.to_rgba(255)
    outline = (0, 0, 0, 0)
    
    try:
        stamp = render_multiline_stamp_center(
            text=text_raw,
            font=cast(ImageFont.ImageFont, font),
            fillrgba=fill,
            outlinergba=outline,
            spacing=spacing,
            bold=bool(spec.bold),
            underline=bool(spec.underline),
            italic=bool(spec.italic),
            italicshear=0.25,
            pad=max(10, font_px // 3),
            align=spec.align,
            bg_enabled=spec.bg_enabled,
            bg_color=spec.bg_color.to_rgba(spec.bg_opacity),
        )
    except Exception as exc:
        raise RenderError(f"Text render failed: {exc!r}") from exc
    
    result = apply_opacity(stamp, int(spec.opacity))
    debug_print(f"[DEBUG _make_text_stamp] final stamp size: {result.width}x{result.height}")
    
    return result


def _scale_image(im: Image.Image, scale_pct: int) -> Image.Image:
    scale = clamp_int(scale_pct, 1, 200)
    if scale == 100:
        return im
    nw = max(1, int(im.width * scale / 100.0))
    nh = max(1, int(im.height * scale / 100.0))
    return im.resize((nw, nh), resample=Image.Resampling.LANCZOS)


def _make_combined_stamp(
    *,
    wm_image: Image.Image,
    text_stamp: Image.Image,
    scale_pct: int,
) -> Image.Image:
    """이미지 워터마크 하단에 텍스트를 붙여서 합성 stamp 생성"""
    wm_scaled = _scale_image(wm_image, scale_pct)
    
    w = max(wm_scaled.width, text_stamp.width)
    h = wm_scaled.height + text_stamp.height
    
    combined = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    
    img_x = (w - wm_scaled.width) // 2
    combined.alpha_composite(wm_scaled, (img_x, 0))
    
    txt_x = (w - text_stamp.width) // 2
    txt_y = wm_scaled.height
    combined.alpha_composite(text_stamp, (txt_x, txt_y))
    
    return combined


def _calculate_metadata_area(
    canvas_w: int,
    canvas_h: int,
    cfg: JobConfig,
    band_top_offset: int = 0,
    band_bottom_offset: int = 0,
) -> Optional[Tuple[int, int, int, int]]:
    """메타데이터 오버레이가 차지할 대략적인 영역 계산"""
    if not cfg.meta.enabled:
        return None
    
    font_px = int(min(canvas_w, canvas_h) * (cfg.meta.size_pct / 100.0))
    lines = max(1, cfg.meta.template.count('\n') + 1)
    meta_h = int(font_px * lines * 1.5 + cfg.meta.padding_px * 2)
    meta_w = int(canvas_w * 0.35)
    
    if cfg.meta.logo_enabled and cfg.meta_logo_path:
        if cfg.meta.logo_position in ["left", "right"]:
            meta_w = int(meta_w * 1.3)
        else:
            meta_h = int(meta_h * 1.5)
    
    pad = int(cfg.meta.padding_px)
    max_w = int(canvas_w * 0.4)
    max_h = int(canvas_h * 0.4)
    meta_w = min(meta_w, max_w)
    meta_h = min(meta_h, max_h)
    
    if cfg.meta.pos == "TL":
        x1, y1 = 0, band_top_offset
        x2, y2 = meta_w + pad, meta_h + pad + band_top_offset
    elif cfg.meta.pos == "TR":
        x1, y1 = canvas_w - meta_w - pad, band_top_offset
        x2, y2 = canvas_w, meta_h + pad + band_top_offset
    elif cfg.meta.pos == "BL":
        x1, y1 = 0, canvas_h - meta_h - pad - band_bottom_offset
        x2, y2 = meta_w + pad, canvas_h - band_bottom_offset
    else:  # "BR"
        x1, y1 = canvas_w - meta_w - pad, canvas_h - meta_h - pad - band_bottom_offset
        x2, y2 = canvas_w, canvas_h - band_bottom_offset
    
    x1 = max(0, x1)
    y1 = max(0, y1)
    x2 = min(canvas_w, x2)
    y2 = min(canvas_h, y2)
    
    if x2 <= x1 or y2 <= y1:
        warning_print(f"Invalid metadata area: ({x1}, {y1}, {x2}, {y2})")
        return None
    
    reserved_w = x2 - x1
    reserved_h = y2 - y1
    reserved_pct = (reserved_w * reserved_h) / (canvas_w * canvas_h) * 100
    
    debug_print(f"[DEBUG] Metadata reserved: ({x1}, {y1}, {x2}, {y2}), {reserved_pct:.1f}%", flush=True)
    
    if reserved_pct > 30:
        warning_print(f"Metadata reserved area is too large ({reserved_pct:.1f}%)")
    
    return (x1, y1, x2, y2)


def _calc_anchor_position(
    canvas_w: int,
    canvas_h: int,
    box_w: int,
    box_h: int,
    anchor: str,
    band_top_offset: int = 0,
    band_bottom_offset: int = 0,
) -> Tuple[int, int]:
    """앵커 위치 계산"""
    if anchor[0] == 'T':
        y = 0
    elif anchor[0] == 'M':
        usable_h = canvas_h - band_top_offset - band_bottom_offset
        y = band_top_offset + (usable_h - box_h) // 2
    else:  # B
        y = canvas_h - box_h
    
    if anchor[1] == 'L':
        x = 0
    elif anchor[1] == 'C':
        x = (canvas_w - box_w) // 2
    else:  # R
        x = canvas_w - box_w
    
    return clamp_int(x, 0, canvas_w - box_w), clamp_int(y, 0, canvas_h - box_h)


# ========================================
# 새로운 헬퍼 함수들 (중복 제거)
# ========================================

def _apply_band_with_offset(
    base: Image.Image,
    cfg: JobConfig,
) -> Tuple[Image.Image, int, bool]:
    """밴드 적용 및 offset 계산
    
    Returns:
        (밴드 적용된 이미지, band_offset_y, band_applied_early)
    """

    
    band_offset_y = 0
    band_applied_early = False
    
    if cfg.band.enabled and cfg.band.position == "outside":
        base = apply_band(base, cfg.band)
        band_applied_early = True
        
        if cfg.preview.placement_mode == "manual":
            band_h = int(cfg.band.size_px)
            if cfg.band.top_enabled:
                band_offset_y = band_h
            debug_print(f"[DEBUG] Manual mode: band_offset_y={band_offset_y}", flush=True)
        else:
            debug_print(f"[DEBUG] Fixed/Random mode: band_offset_y=0", flush=True)
        
        debug_print(f"[DEBUG] Band applied BEFORE watermarking (outside mode)", flush=True)
        debug_print(f"[DEBUG] Canvas size after band: {base.size}", flush=True)
    
    return base, band_offset_y, band_applied_early


def _combine_logo_and_text(
    text_stamp: Image.Image,
    logo_img: Image.Image,
    logo_position: str,
    spacing_px: int = 0,
) -> Image.Image:
    """로고와 텍스트 합성
    
    Args:
        text_stamp: 텍스트 stamp
        logo_img: 로고 이미지 (이미 리사이즈/투명도 적용됨)
        logo_position: "left" | "right" | "top" | "bottom"
        spacing_px: 로고와 텍스트 사이 간격
    
    Returns:
        합성된 stamp
    """
    logo_w, logo_h = logo_img.size
    text_w, text_h = text_stamp.size
    
    if logo_position == "left":
        combined_w = logo_w + spacing_px + text_w
        combined_h = max(logo_h, text_h)
        final_stamp = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        logo_y = (combined_h - logo_h) // 2
        final_stamp.alpha_composite(logo_img, (0, logo_y))
        
        text_x = logo_w + spacing_px
        text_y = (combined_h - text_h) // 2
        final_stamp.alpha_composite(text_stamp, (text_x, text_y))
    
    elif logo_position == "right":
        combined_w = text_w + spacing_px + logo_w
        combined_h = max(logo_h, text_h)
        final_stamp = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        text_y = (combined_h - text_h) // 2
        final_stamp.alpha_composite(text_stamp, (0, text_y))
        
        logo_x = text_w + spacing_px
        logo_y = (combined_h - logo_h) // 2
        final_stamp.alpha_composite(logo_img, (logo_x, logo_y))
    
    elif logo_position == "top":
        combined_w = max(logo_w, text_w)
        combined_h = logo_h + spacing_px + text_h
        final_stamp = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        logo_x = (combined_w - logo_w) // 2
        final_stamp.alpha_composite(logo_img, (logo_x, 0))
        
        text_x = (combined_w - text_w) // 2
        text_y = logo_h + spacing_px
        final_stamp.alpha_composite(text_stamp, (text_x, text_y))
    
    else:  # bottom
        combined_w = max(logo_w, text_w)
        combined_h = text_h + spacing_px + logo_h
        final_stamp = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        text_x = (combined_w - text_w) // 2
        final_stamp.alpha_composite(text_stamp, (text_x, 0))
        
        logo_x = (combined_w - logo_w) // 2
        logo_y = text_h + spacing_px
        final_stamp.alpha_composite(logo_img, (logo_x, logo_y))
    
    return final_stamp


def _render_metadata_overlay(
    base: Image.Image,
    cfg: JobConfig,
    assets: RenderAssets,
    pil_src_for_exif: Image.Image,
    stop_callback: Optional[Callable[[], bool]] = None,
) -> Image.Image:
    """메타데이터 오버레이 렌더링"""
    
    # 중단 체크 헬퍼
    def check_stop():
        if stop_callback and stop_callback():
            raise InterruptedError("Metadata cancelled")
    
    if not cfg.meta.enabled:
        return base
    
    check_stop()  # 시작 전 체크
    
    try:
        
        debug_print(f"[DEBUG] Metadata template: '{cfg.meta.template}'", flush=True)
        
        check_stop()  # EXIF 추출 전 체크
        
        tokens = _extract_meta_tokens(pil_src_for_exif)
        debug_print(f"[DEBUG] Extracted tokens: {tokens}", flush=True)
        
        check_stop()  # 템플릿 적용 전 체크
        
        text = _apply_template(cfg.meta.template, tokens)
        debug_print(f"[DEBUG] Applied text: '{text}'", flush=True)
        
        if not text.strip():
            debug_print("[DEBUG] No text after template, skipping metadata", flush=True)
            return base
        
        check_stop()  # 렌더링 전 체크
        
        canvas_w, canvas_h = base.size
        font_px = clamp_int(int(round(min(canvas_w, canvas_h) * (float(cfg.meta.size_pct) / 100.0))), 8, 220)
        
        font_bytes = assets.font_bytes_map.get(cfg.meta.font_key)
        if not font_bytes:
            warning_print(f"Font '{cfg.meta.font_key}' not found for metadata")
            return base
        
        font = load_font_from_bytes(font_bytes, size=font_px)
        spacing = multiline_spacing_default(font_px)
        fill = cfg.meta.color.to_rgba(255)
        outline = (0, 0, 0, 0)
        
        check_stop()  # 텍스트 stamp 생성 전 체크
        
        text_stamp = render_multiline_stamp_center(
            text=text,
            font=cast(ImageFont.ImageFont, font),
            fillrgba=fill,
            outlinergba=outline,
            spacing=spacing,
            bold=cfg.meta.bold,
            italic=cfg.meta.italic,
            underline=cfg.meta.underline,
            italicshear=0.25,
            pad=max(10, font_px // 3),
            align=cfg.meta.align,
            bg_enabled=cfg.meta.bg_enabled,
            bg_color=cfg.meta.bg_color.to_rgba(cfg.meta.bg_opacity),
        )
        
        text_stamp = apply_opacity(text_stamp, int(cfg.meta.opacity))
        
        check_stop()  # 로고 로드 전 체크
        
        # 로고 합성
        final_stamp = text_stamp
        if cfg.meta.logo_enabled and cfg.meta_logo_path:
            try:
                logo_img = Image.open(cfg.meta_logo_path)
                logo_img = apply_exif_orientation(logo_img)
                logo_img = logo_img.convert("RGBA")
                
                logo_h = text_stamp.height
                ratio = logo_h / logo_img.height
                logo_w = int(round(logo_img.width * ratio))
                logo_img = logo_img.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
                logo_img = apply_opacity(logo_img, int(cfg.meta.opacity))
                
                final_stamp = _combine_logo_and_text(
                    text_stamp=text_stamp,
                    logo_img=logo_img,
                    logo_position=cfg.meta.logo_position,
                )
            except Exception as e:
                warning_print(f"Failed to load metadata logo: {e}")
        
        check_stop()  # 합성 전 체크
        
        # 위치 계산 및 합성
        pad = clamp_int(int(cfg.meta.padding_px), 0, 300)
        
        if cfg.meta.pos == "TL":
            x = pad
            y = pad
        elif cfg.meta.pos == "TR":
            x = max(pad, canvas_w - final_stamp.width - pad)
            y = pad
        elif cfg.meta.pos == "BL":
            x = pad
            y = max(pad, canvas_h - final_stamp.height - pad)
        else:  # "BR"
            x = max(pad, canvas_w - final_stamp.width - pad)
            y = max(pad, canvas_h - final_stamp.height - pad)
        
        out = alpha_composite_at(base, final_stamp, x, y)
        debug_print(f"[DEBUG] Metadata applied at ({x},{y}), text='{text[:50]}...'", flush=True)
        
        return out
    
    except InterruptedError:
        raise  # 중단 예외는 그대로 전달
    
    except Exception as e:
        error_print(f"Metadata overlay failed: {e}")
        traceback.print_exc()
        return base


def _apply_placements(
    base: Image.Image,
    placements: Sequence[OverlayPlacement],
    cfg: JobConfig,
    assets: RenderAssets,
    band_offset_y: int = 0,
    stop_callback: Optional[Callable[[], bool]] = None, 
) -> Image.Image:
    """Placements 렌더링 (워터마크 적용)"""
    
    # 중단 체크 헬퍼
    def check_stop():
        if stop_callback and stop_callback():
            raise InterruptedError("Placement cancelled")
    
    w, h = base.size
    
    # 결합 모드용 텍스트 stamp
    text_stamp_for_combine = None
    if cfg.text_wm.enabled and cfg.text_wm.combine_with_image and cfg.image_wm.enabled and assets.wm_images_rgba:
        check_stop() 
        text_stamp_for_combine = _make_text_stamp(
            font_bytes_map=assets.font_bytes_map,
            canvas_w=w,
            canvas_h=h,
            cfg=cfg,
        )
    
    # 일반 텍스트 stamp
    check_stop() 
    text_stamp = _make_text_stamp(
        font_bytes_map=assets.font_bytes_map,
        canvas_w=w,
        canvas_h=h,
        cfg=cfg,
    )
    
    out = base.copy()
    debug_print(f"[DEBUG] Applying {len(placements)} placements, band_offset_y={band_offset_y}", flush=True)
    
    # 각 placement마다 중단 체크
    for i, p in enumerate(placements):
        check_stop()  # 각 워터마크 적용 전 체크
        
        # outside 밴드일 때 Y좌표 보정
        if band_offset_y != 0:
            adjusted_rect = OverlayRect(
                x=p.rect.x,
                y=p.rect.y + band_offset_y,
                w=p.rect.w,
                h=p.rect.h
            )
            rect = adjusted_rect.clamp_inside(w, h)
        else:
            rect = p.rect.clamp_inside(w, h)
        
        x, y = int(rect.x), int(rect.y)
        
        # 결합 모드
        if p.overlay_id.startswith("combined_") and text_stamp_for_combine is not None:
            idx = int(p.source_index or 0)
            idx = max(0, min(idx, len(assets.wm_images_rgba) - 1))
            wm = assets.wm_images_rgba[idx]
            
            combined = _make_combined_stamp(
                wm_image=wm,
                text_stamp=text_stamp_for_combine,
                scale_pct=int(cfg.image_wm.scale_pct),
            )
            combined = apply_opacity(combined, int(cfg.image_wm.opacity))
            out = alpha_composite_at(out, combined, x, y)
            continue
        
        # 일반 이미지 워터마크
        if p.kind == OverlayKind.IMAGE_WATERMARK:
            if not cfg.image_wm.enabled or not assets.wm_images_rgba:
                continue
            
            idx = int(p.source_index or 0)
            idx = max(0, min(idx, len(assets.wm_images_rgba) - 1))
            wm = assets.wm_images_rgba[idx]
            
            wm2 = _scale_image(wm, int(cfg.image_wm.scale_pct))
            wm2 = apply_opacity(wm2, int(cfg.image_wm.opacity))
            out = alpha_composite_at(out, wm2, x, y)
        
        # 일반 텍스트 워터마크
        elif p.kind == OverlayKind.TEXT_WATERMARK:
            if not cfg.text_wm.enabled or text_stamp is None:
                continue
            
            out = alpha_composite_at(out, text_stamp, x, y)
    
    return out


def _apply_resize(
    img: Image.Image,
    target_width: int,
) -> Tuple[Image.Image, float]:
    """리사이즈 적용
    
    Returns:
        (리사이즈된 이미지, resize_ratio)
    """
    if target_width <= 0:
        return img, 1.0
    
    w, h = img.size
    
    if target_width >= w:
        return img, 1.0
    
    resize_ratio = target_width / w
    new_h = int(h * resize_ratio)
    resized = img.resize((target_width, new_h), Image.Resampling.LANCZOS)
    debug_print(f"[DEBUG] Resized to {target_width}x{new_h}, ratio={resize_ratio:.3f}", flush=True)
    
    return resized, resize_ratio


# ========================================
# 핵심 렌더링 함수 (통합)
# ========================================

def _render_core(
    *,
    src_path: str,
    cfg: JobConfig,
    assets: RenderAssets,
    placements: Sequence[OverlayPlacement],
    stop_callback: Optional[Callable[[], bool]] = None,
) -> Tuple[Image.Image, float]:
    """핵심 렌더링 로직"""
    
    def check_stop():
        if stop_callback and stop_callback():
            raise InterruptedError("Rendering cancelled")
    
    from services.band_render import apply_band
    
    if placements is None:
        placements = []
    
    check_stop()
    
    # EXIF용 원본 이미지
    try:
        pil_src_for_exif = Image.open(src_path)
        pil_src_for_exif = apply_exif_orientation(pil_src_for_exif)
    except Exception as exc:
        raise RenderError(f"Open image failed: {exc!r}") from exc
    
    base = pil_src_for_exif.convert("RGBA")
    
    check_stop()
    
    # 1. 밴드 적용
    base, band_offset_y, band_applied_early = _apply_band_with_offset(base, cfg)
    
    check_stop()
    
    # 2. Placements 적용 ( stop_callback 전달)
    out = _apply_placements(
        base, 
        placements, 
        cfg, 
        assets, 
        band_offset_y,
        stop_callback=stop_callback
    )
    
    check_stop()
    
    # 3. 메타데이터 오버레이  stop_callback 전달)
    out = _render_metadata_overlay(
        out, 
        cfg, 
        assets, 
        pil_src_for_exif,
        stop_callback=stop_callback
    )
    
    check_stop()
    
    # 4. inside 밴드
    if cfg.band.enabled and cfg.band.position == "inside" and not band_applied_early:
        try:
            out = apply_band(out, cfg.band)
        except Exception as e:
            error_print(f"Band apply failed: {e}")
    
    check_stop()
    
    # 5. 리사이즈
    out, resize_ratio = _apply_resize(out, cfg.output.resize_width)
    
    check_stop()
    
    return out, resize_ratio


# ========================================
# Public API (기존 함수 유지, 내부는 _render_core 호출)
# ========================================

def render_preview(
    *,
    src_path: str,
    cfg: JobConfig,
    assets: RenderAssets,
    placements: Sequence[OverlayPlacement],
) -> Tuple[Image.Image, float]:
    """미리보기 이미지 렌더링
    
    Returns:
        (렌더링된 이미지, resize_ratio)
    """
    return _render_core(
        src_path=src_path,
        cfg=cfg,
        assets=assets,
        placements=placements,
    )


def render_for_batch(
    *,
    src_path: str,
    cfg: JobConfig,
    assets: RenderAssets,
    placements: Sequence[OverlayPlacement],
    stop_callback: Optional[Callable[[], bool]] = None,
) -> Image.Image:
    """
    배치 처리용 렌더링 (중단 가능)
    """
    
    def check_stop():
        if stop_callback and stop_callback():
            raise InterruptedError("Rendering cancelled by user")
    
    try:
        check_stop()
        
        # stop_callback 전달
        out, resize_ratio = _render_core(
            src_path=src_path,
            cfg=cfg,
            assets=assets,
            placements=placements,
            stop_callback=stop_callback, 
        )
        
        check_stop()
        
        return out
    
    except InterruptedError:
        raise
    
    except Exception as exc:
        raise RenderError(f"Batch render failed: {exc!r}") from exc


# ========================================
# build_auto_placements 관련 헬퍼 함수들
# ========================================

def _prepare_canvas_for_placement(
    canvas_size: Tuple[int, int],
    cfg: JobConfig,
    force_main_area_only: bool = False,
) -> Tuple[int, int, int, int, int, int]:
    """캔버스 준비 및 밴드 offset 계산
    
    Returns:
        (w, h, band_top_offset, band_bottom_offset, band_top_px, band_bottom_px)
    """
    w, h = canvas_size
    band_top_offset = 0
    band_bottom_offset = 0
    band_top_px = 0
    band_bottom_px = 0
    
    placement_mode = cfg.preview.placement_mode
    
    # FIXED/RANDOM: 확장 캔버스 사용
    # MANUAL: 메인 영역만 사용
    if placement_mode != "manual" and not force_main_area_only and cfg.band.enabled and cfg.band.position == "outside":
        band_h = int(cfg.band.size_px)
        extra_top = band_h if cfg.band.top_enabled else 0
        extra_bottom = band_h if cfg.band.bottom_enabled else 0

        band_top_px = extra_top
        band_bottom_px = extra_bottom

        h = h + extra_top + extra_bottom
        debug_print(f"[DEBUG] Canvas extended for outside band: {w}x{h}", flush=True)

        band_top_offset = band_top_px
        band_bottom_offset = band_bottom_px
    
    elif placement_mode == "manual" or force_main_area_only:
        debug_print(f"[DEBUG] Force main area only: canvas remains {w}x{h}", flush=True)
    
    elif cfg.band.enabled and cfg.band.position == "inside":
        band_top_offset, band_bottom_offset = get_band_offset(cfg.band)
    
    return w, h, band_top_offset, band_bottom_offset, band_top_px, band_bottom_px


def _reserve_metadata_area(
    w: int,
    h: int,
    cfg: JobConfig,
) -> List[Tuple[int, int, int, int]]:
    """메타데이터 영역 예약
    
    Returns:
        existing 리스트 (메타데이터 영역 포함)
    """
    existing: List[Tuple[int, int, int, int]] = []
    
    if cfg.meta.enabled:
        meta_reserved = _calculate_metadata_area(
            w, h, cfg,
            band_top_offset=0,
            band_bottom_offset=0
        )
        if meta_reserved:
            existing.append(meta_reserved)
            debug_print(f"[DEBUG] Metadata area reserved: {meta_reserved}", flush=True)
    
    return existing


def _place_image_watermarks_multi(
    w: int,
    h: int,
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    existing: List[Tuple[int, int, int, int]],
    min_dist: int,
) -> Tuple[List[OverlayPlacement], List[Tuple[int, int, int, int]]]:
    """멀티 모드 이미지 워터마크 배치
    
    Returns:
        (placements, updated_existing)
    """
    placements: List[OverlayPlacement] = []
    count = int(cfg.image_wm.count)
    wm_count = len(wm_images_rgba)
    
    if wm_count == 0:
        warning_print("Multi mode enabled but no watermark images loaded", flush=True)
        return placements, existing
    
    # 각 워터마크에 할당할 개수 계산
    base_count = count // wm_count
    extra = count % wm_count
    
    wm_distribution = [base_count] * wm_count
    extra_indices = random.sample(range(wm_count), extra)
    for idx in extra_indices:
        wm_distribution[idx] += 1
    
    debug_print(f"[DEBUG] Multi mode: total={count}, wm_count={wm_count}, dist={wm_distribution}", flush=True)
    
    # 배치 리스트 생성
    placement_list = []
    for wm_idx, cnt in enumerate(wm_distribution):
        placement_list.extend([wm_idx] * cnt)
    random.shuffle(placement_list)
    
    # 실제 배치
    for i, wm_idx in enumerate(placement_list):
        wm = wm_images_rgba[wm_idx]
        wm2 = _scale_image(wm, int(cfg.image_wm.scale_pct))
        wm2 = apply_opacity(wm2, int(cfg.image_wm.opacity))
        box_w, box_h = int(wm2.width), int(wm2.height)
        
        coords = place_with_min_distance(
            PlacementRequest(
                canvas_w=w,
                canvas_h=h,
                box_w=box_w,
                box_h=box_h,
                count=1,
                existing_xyxy=existing,
                min_distance_px=min_dist,
            )
        )
        
        if not coords:
            warning_print(f"Failed to place wm_{i} (multi), stopping placement", flush=True)
            break
        
        x, y = coords[0]
        existing.append((x, y, x + box_w, y + box_h))
        placements.append(
            OverlayPlacement(
                overlay_id=f"wm_{i}",
                kind=OverlayKind.IMAGE_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
                source_index=wm_idx,
            )
        )
        debug_print(f"[DEBUG] Multi wm_{i} at ({x},{y}), wm_idx={wm_idx}", flush=True)
    
    return placements, existing


def _place_image_watermarks_single(
    w: int,
    h: int,
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    existing: List[Tuple[int, int, int, int]],
    min_dist: int,
) -> Tuple[List[OverlayPlacement], List[Tuple[int, int, int, int]]]:
    """단일 모드 이미지 워터마크 배치
    
    Returns:
        (placements, updated_existing)
    """
    placements: List[OverlayPlacement] = []
    count = int(cfg.image_wm.count)
    
    if len(wm_images_rgba) == 0:
        warning_print("Single mode but no watermark images loaded", flush=True)
        return placements, existing
    
    debug_print(f"[DEBUG] Single mode: count={count}, using wm_idx=0", flush=True)
    
    wm_idx = 0
    for i in range(count):
        wm = wm_images_rgba[wm_idx]
        wm2 = _scale_image(wm, int(cfg.image_wm.scale_pct))
        wm2 = apply_opacity(wm2, int(cfg.image_wm.opacity))
        box_w, box_h = int(wm2.width), int(wm2.height)
        
        coords = place_with_min_distance(
            PlacementRequest(
                canvas_w=w,
                canvas_h=h,
                box_w=box_w,
                box_h=box_h,
                count=1,
                existing_xyxy=existing,
                min_distance_px=min_dist,
            )
        )
        
        if not coords:
            warning_print(f"Failed to place wm_{i}, stopping placement", flush=True)
            break
        
        x, y = coords[0]
        existing.append((x, y, x + box_w, y + box_h))
        placements.append(
            OverlayPlacement(
                overlay_id=f"wm_{i}",
                kind=OverlayKind.IMAGE_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
                source_index=wm_idx,
            )
        )
        debug_print(f"[DEBUG] Single wm_{i} at ({x},{y})", flush=True)
    
    return placements, existing


def _place_text_watermarks_random(
    w: int,
    h: int,
    cfg: JobConfig,
    text_stamp: Image.Image,
    existing: List[Tuple[int, int, int, int]],
    min_dist: int,
) -> Tuple[List[OverlayPlacement], List[Tuple[int, int, int, int]]]:
    """RANDOM 모드 텍스트 워터마크 배치
    
    Returns:
        (placements, updated_existing)
    """
    placements: List[OverlayPlacement] = []
    box_w, box_h = int(text_stamp.width), int(text_stamp.height)
    text_count = int(cfg.text_wm.count)
    
    debug_print(f"[DEBUG] Text watermark RANDOM mode: count={text_count}", flush=True)
    
    for i in range(text_count):
        coords = place_with_min_distance(
            PlacementRequest(
                canvas_w=w,
                canvas_h=h,
                box_w=box_w,
                box_h=box_h,
                count=1,
                existing_xyxy=existing,
                min_distance_px=min_dist,
            )
        )
        
        if not coords:
            warning_print(f"Failed to place text_{i}, stopping placement", flush=True)
            break
        
        x, y = coords[0]
        existing.append((x, y, x + box_w, y + box_h))
        placements.append(
            OverlayPlacement(
                overlay_id=f"text_{i}",
                kind=OverlayKind.TEXT_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
            )
        )
        debug_print(f"[DEBUG] Random text_{i} at ({x},{y})", flush=True)
    
    return placements, existing


# ========================================
# build_auto_placements 분할 함수들
# ========================================

def _build_combined_mode(
    w: int,
    h: int,
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    font_bytes_map: Dict[str, bytes],
    existing: List[Tuple[int, int, int, int]],
    min_dist: int,
    band_top_offset: int,
    band_bottom_offset: int,
) -> List[OverlayPlacement]:
    """결합 모드 (이미지 + 텍스트) placements 생성"""
    placements: List[OverlayPlacement] = []
    placement_mode = cfg.preview.placement_mode
    
    text_stamp = _make_text_stamp(font_bytes_map=font_bytes_map, canvas_w=w, canvas_h=h, cfg=cfg)
    if text_stamp is None:
        debug_print("[DEBUG] No text stamp in combined mode, skipping", flush=True)
        return placements
    
    # 배치할 개수 및 워터마크 인덱스 리스트 결정
    if placement_mode == "fixed":
        count = 1
        placement_list = [0]  # 첫 번째 워터마크만
    elif cfg.image_wm.use_multi:
        # 멀티 모드: count 개수만큼, 각 워터마크 골고루 분배
        count = int(cfg.image_wm.count)
        wm_count = len(wm_images_rgba)
        base_count = count // wm_count
        extra = count % wm_count
        
        wm_distribution = [base_count] * wm_count
        extra_indices = random.sample(range(wm_count), extra)
        for idx in extra_indices:
            wm_distribution[idx] += 1
        
        debug_print(f"[DEBUG] Multi+Combine: count={count}, distribution={wm_distribution}", flush=True)
        
        placement_list = []
        for wm_idx, cnt in enumerate(wm_distribution):
            placement_list.extend([wm_idx] * cnt)
        random.shuffle(placement_list)
    else:
        # 단일 모드: 첫 번째 워터마크만 사용
        count = int(cfg.image_wm.count)
        placement_list = [0] * count
    
    #count = max(1, min(len(placement_list), 300))
    count = min(len(placement_list), 300)
    if count == 0:
        return placements
    
    debug_print(f"[DEBUG] Creating {count} combined stamps", flush=True)
    
    for i in range(count):
        wm_idx = placement_list[i]
        wm = wm_images_rgba[wm_idx]
        
        combined = _make_combined_stamp(
            wm_image=wm,
            text_stamp=text_stamp,
            scale_pct=int(cfg.image_wm.scale_pct),
        )
        combined = apply_opacity(combined, int(cfg.image_wm.opacity))
        box_w, box_h = int(combined.width), int(combined.height)
        
        if placement_mode == "fixed":
            # 결합 모드에서는 이미지 앵커 사용 + 밴드 오프셋 적용
            anchor = cfg.preview.fixed_anchor_img
            x, y = _calc_anchor_position(w, h, box_w, box_h, anchor, band_top_offset, band_bottom_offset)
        else:
            # RANDOM 모드
            coords = place_with_min_distance(
                PlacementRequest(
                    canvas_w=w,
                    canvas_h=h,
                    box_w=box_w,
                    box_h=box_h,
                    count=1,
                    existing_xyxy=existing,
                    min_distance_px=min_dist,
                )
            )
            
            if not coords:
                warning_print(f"Failed to place combined_{i}, stopping placement", flush=True)
                break
            
            x, y = coords[0]
        
        existing.append((x, y, x + box_w, y + box_h))
        placements.append(
            OverlayPlacement(
                overlay_id=f"combined_{i}",
                kind=OverlayKind.IMAGE_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
                source_index=wm_idx,
            )
        )
        debug_print(f"[DEBUG] Combined_{i} at ({x},{y}), wm_idx={wm_idx}", flush=True)
    
    return placements


def _build_fixed_mode(
    w: int,
    h: int,
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    font_bytes_map: Dict[str, bytes],
    existing: List[Tuple[int, int, int, int]],
    band_top_offset: int,
    band_bottom_offset: int,
) -> List[OverlayPlacement]:
    """FIXED 모드 placements 생성"""
    placements: List[OverlayPlacement] = []
    
    # 이미지 워터마크 (이미지 앵커 사용 + 밴드 오프셋 적용)
    if cfg.image_wm.enabled and wm_images_rgba:
        anchor_img = cfg.preview.fixed_anchor_img
        wm_idx = 0  # 첫 번째 워터마크만
        wm = wm_images_rgba[wm_idx]
        wm2 = _scale_image(wm, int(cfg.image_wm.scale_pct))
        wm2 = apply_opacity(wm2, int(cfg.image_wm.opacity))
        box_w, box_h = int(wm2.width), int(wm2.height)
        
        x, y = _calc_anchor_position(w, h, box_w, box_h, anchor_img, band_top_offset, band_bottom_offset)
        placements.append(
            OverlayPlacement(
                overlay_id="wm_0",
                kind=OverlayKind.IMAGE_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
                source_index=wm_idx,
            )
        )
        existing.append((x, y, x + box_w, y + box_h))
        debug_print(f"[DEBUG] Fixed wm_0 at ({x},{y}), anchor={anchor_img}", flush=True)
    
    # 텍스트 워터마크 (텍스트 앵커 사용 + 밴드 오프셋 적용)
    stamp = _make_text_stamp(font_bytes_map=font_bytes_map, canvas_w=w, canvas_h=h, cfg=cfg)
    if cfg.text_wm.enabled and stamp is not None and not cfg.text_wm.combine_with_image:
        anchor_text = cfg.preview.fixed_anchor_text
        box_w, box_h = int(stamp.width), int(stamp.height)
        
        x, y = _calc_anchor_position(w, h, box_w, box_h, anchor_text, band_top_offset, band_bottom_offset)
        
        placements.append(
            OverlayPlacement(
                overlay_id="text_0",
                kind=OverlayKind.TEXT_WATERMARK,
                rect=OverlayRect(x=x, y=y, w=box_w, h=box_h),
            )
        )
        existing.append((x, y, x + box_w, y + box_h))
        debug_print(f"[DEBUG] Fixed text_0 at ({x},{y}), anchor={anchor_text}", flush=True)
    
    return placements


def _build_random_mode(
    w: int,
    h: int,
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    font_bytes_map: Dict[str, bytes],
    existing: List[Tuple[int, int, int, int]],
    min_dist: int,
) -> List[OverlayPlacement]:
    """RANDOM 모드 placements 생성"""
    placements: List[OverlayPlacement] = []
    
    # 이미지 워터마크
    if cfg.image_wm.enabled and wm_images_rgba:
        if cfg.image_wm.use_multi:
            img_placements, existing = _place_image_watermarks_multi(
                w, h, cfg, wm_images_rgba, existing, min_dist
            )
        else:
            img_placements, existing = _place_image_watermarks_single(
                w, h, cfg, wm_images_rgba, existing, min_dist
            )
        placements.extend(img_placements)
    
    # 텍스트 워터마크
    stamp = _make_text_stamp(font_bytes_map=font_bytes_map, canvas_w=w, canvas_h=h, cfg=cfg)
    if cfg.text_wm.enabled and stamp is not None and not cfg.text_wm.combine_with_image:
        text_placements, existing = _place_text_watermarks_random(
            w, h, cfg, stamp, existing, min_dist
        )
        placements.extend(text_placements)
    
    return placements


# ========================================
# Public API: build_auto_placements (리팩토링)
# ========================================

def build_auto_placements(
    *,
    canvas_size: Tuple[int, int],
    cfg: JobConfig,
    wm_images_rgba: Sequence[Image.Image],
    font_bytes_map: Dict[str, bytes],
    force_main_area_only: bool = False
) -> List[OverlayPlacement]:
    """자동 배치 placements 생성 (리팩토링 버전)"""

    # 원본 크기 그대로 사용 (회전 무시)
    w, h = canvas_size  # 5712x4284

    # 1. 캔버스 준비 및 밴드 offset 계산
    w, h, band_top_offset, band_bottom_offset, band_top_px, band_bottom_px = _prepare_canvas_for_placement(
        canvas_size, cfg, force_main_area_only
    )
    
    if w <= 0 or h <= 0:
        warning_print(f"Invalid canvas size: {w}x{h}")
        return []
    
    # 2. 메타데이터 영역 예약
    existing = _reserve_metadata_area(w, h, cfg)
    
    min_dist = int(cfg.preview.min_distance_px)
    placement_mode = cfg.preview.placement_mode
    
    # 디버깅 출력
    debug_print(f"\n[DEBUG build_auto_placements] ========== START ==========", flush=True)
    debug_print(f"[DEBUG] Canvas: {w}x{h}, Mode: {placement_mode}, Min dist: {min_dist}", flush=True)
    debug_print(f"[DEBUG] Band: {cfg.band.position if cfg.band.enabled else 'disabled'}", flush=True)
    debug_print(f"[DEBUG] Img WM: enabled={cfg.image_wm.enabled}, count={cfg.image_wm.count}, multi={cfg.image_wm.use_multi}", flush=True)
    debug_print(f"[DEBUG] Text WM: enabled={cfg.text_wm.enabled}, count={cfg.text_wm.count}, combine={cfg.text_wm.combine_with_image}", flush=True)
    debug_print(f"[DEBUG] ========================================\n", flush=True)
    
    # 3. 모드별 placements 생성
    placements: List[OverlayPlacement] = []
    
    # 결합 모드
    if cfg.text_wm.enabled and cfg.text_wm.combine_with_image and cfg.image_wm.enabled and wm_images_rgba:
        placements = _build_combined_mode(
            w, h, cfg, wm_images_rgba, font_bytes_map, existing, min_dist,
            band_top_offset, band_bottom_offset
        )
    
    # FIXED 모드
    elif placement_mode == "fixed":
        placements = _build_fixed_mode(
            w, h, cfg, wm_images_rgba, font_bytes_map, existing,
            band_top_offset, band_bottom_offset
        )
    
    # RANDOM 모드
    else:
        placements = _build_random_mode(
            w, h, cfg, wm_images_rgba, font_bytes_map, existing, min_dist
        )
    
    # 종료 로그
    debug_print(f"\n[DEBUG build_auto_placements] ========== END ==========", flush=True)
    debug_print(f"[DEBUG] Total placements created: {len(placements)}", flush=True)
    for i, p in enumerate(placements):
        debug_print(f"[DEBUG]   {i}: {p.overlay_id} at ({p.rect.x}, {p.rect.y})", flush=True)
    debug_print(f"[DEBUG] ========================================\n", flush=True)
    
    return placements
