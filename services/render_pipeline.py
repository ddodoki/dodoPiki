# services/render_pipeline.py

from __future__ import annotations

import os
import traceback
from typing import Callable, Optional, Sequence

from PIL import Image

from domain.config import JobConfig
from domain.debug import debug_print, error_print, warning_print
from domain.entities import OverlayPlacement
from domain.errors import RenderError
from infra.image_utils import (
    get_exif_orientation,
    open_image_preserve_orientation,
    open_image_safe,
    save_with_preserved_orientation,
)
from services.exif_service import ExifPolicy, build_save_kwargs_for_exif
from services.render_service import RenderAssets, render_for_batch


def save_rendered(
    *,
    src_path: str,
    cfg: JobConfig,
    assets: RenderAssets,
    placements: Sequence[OverlayPlacement],
    stop_callback: Optional[Callable[[], bool]] = None, 
) -> str:
    """원본 픽셀 + EXIF 완벽 보존 저장"""
    
    # 중단 체크 (선택사항)
    if stop_callback and stop_callback():
        raise InterruptedError("Save cancelled by user")
    
    # 1) 원본 열기 (미리보기와 동일)
    try:
        preview_img, original_orientation = open_image_preserve_orientation(src_path)
        debug_print(f"[DEBUG SAVE] Preview size: {preview_img.size}, orientation: {original_orientation}")
    except RuntimeError as e:
        raise RenderError(f"HEIC not supported: {e}") from e
    except Exception as exc:
        raise RenderError(f"Open failed: {exc!r}") from exc
    
    # 중단 체크
    if stop_callback and stop_callback():
        raise InterruptedError("Save cancelled by user")
    
    preview_w, preview_h = preview_img.size
    
    # 2) render_for_batch 사용  stop_callback 전달)
    rendered_img = render_for_batch(
        src_path=src_path,
        cfg=cfg,
        assets=assets,
        placements=placements,
        stop_callback=stop_callback,
    )
    
    debug_print(f"[DEBUG SAVE] Rendered size: {rendered_img.size}")
    
    # 중단 체크
    if stop_callback and stop_callback():
        raise InterruptedError("Save cancelled after render")
    
    # 3) 저장 경로
    out_dir = cfg.output.output_dir or os.path.dirname(src_path)
    os.makedirs(out_dir, exist_ok=True)
    
    base = os.path.basename(src_path)
    stem, _ext = os.path.splitext(base)
    fmt = (cfg.output.format or "JPG").upper()
    if fmt == "JPEG":
        fmt = "JPG"
    
    ext = ".jpg" if fmt == "JPG" else f".{fmt.lower()}"
    dst = os.path.join(out_dir, f"{stem}_wm{ext}")
    
    # 중복 처리
    if not cfg.output.overwrite:
        counter = 1
        while os.path.exists(dst):
            name_part = f"{stem}_wm_{counter}"
            dst = os.path.join(out_dir, f"{name_part}{ext}")
            counter += 1
    
    debug_print(f"[DEBUG SAVE] Destination: {dst}")
    
    # 중단 체크
    if stop_callback and stop_callback():
        raise InterruptedError("Save cancelled before write")
    
    # 4) EXIF kwargs
    try:
        src_for_exif_img, _ = open_image_safe(src_path, apply_orientation=False)
        src_for_exif = src_for_exif_img
    except Exception as e:
        warning_print(f"[WARN] Failed to open for EXIF: {e}, using rendered image")
        src_for_exif = rendered_img
    
    exif_kwargs = build_save_kwargs_for_exif(
        src_pil_for_exif=src_for_exif,
        policy=ExifPolicy(mode=str(cfg.exif.mode), custom_keep_keys=cfg.exif.custom_keep_keys),
    )
    
    # 5) 저장 (미리보기와 동일한 이미지 + EXIF)
    try:
        if fmt == "JPG":
            save_with_preserved_orientation(
                img_original_pixels=rendered_img.convert("RGB"),
                path=dst,
                original_orientation=original_orientation,
                format="JPEG",
                quality=int(cfg.output.quality),
                optimize=True,
                **exif_kwargs,
            )
        elif fmt == "PNG":
            save_with_preserved_orientation(
                img_original_pixels=rendered_img,
                path=dst,
                original_orientation=original_orientation,
                format="PNG",
                compress_level=png_compress_level_from_quality(int(cfg.output.quality)),
                **exif_kwargs,
            )
        elif fmt == "WEBP":
            save_with_preserved_orientation(
                img_original_pixels=rendered_img,
                path=dst,
                original_orientation=original_orientation,
                format="WEBP",
                quality=int(cfg.output.quality),
                method=4,
                **exif_kwargs,
            )
        else:
            save_with_preserved_orientation(
                img_original_pixels=rendered_img,
                path=dst,
                original_orientation=original_orientation,
                format=fmt,
                **exif_kwargs,
            )
        
        # 검증
        saved_img = Image.open(dst)
        saved_orientation = get_exif_orientation(saved_img)
        debug_print(f"[DEBUG SAVE] Verified: {saved_img.size} (orientation={saved_orientation})")
        
    except Exception as exc:
        error_print(f"[ERROR SAVE] Failed: {exc}")
        error_print(traceback.format_exc())
        raise RenderError(f"Save failed: {exc!r}") from exc
    
    return dst


def png_compress_level_from_quality(q: int) -> int:
    """
    PNG 압축 레벨 계산
    
    Args:
        q: 1~100 (UI 품질 슬라이더)
    
    Returns:
        0~9 (Pillow PNG compress_level)
        100 -> 0 (무압축, 빠름, 용량 큼)
        1   -> 9 (최대압축, 느림, 용량 작음)
    """
    q = max(1, min(100, int(q)))
    level = int(round((100 - q) * 9 / 99))
    return max(0, min(9, level))

