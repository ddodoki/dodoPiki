# services/config_mapper.py

from __future__ import annotations

from typing import Any, Dict

from domain.config import JobConfig, alpha_to_opacity
from domain.entities import Rgb


# ========================================
# JobConfig 변환 함수
# ========================================

def color_to_list(color) -> list:
    """Color를 리스트로 변환 (Rgb 객체 또는 리스트 모두 처리)"""
    if isinstance(color, (list, tuple)):
        return list(color)[:3]  # [r, g, b]
    elif isinstance(color, Rgb) or (hasattr(color, 'r') and hasattr(color, 'g') and hasattr(color, 'b')):
        return [color.r, color.g, color.b]
    else:
        return [255, 255, 255]  # 기본값 흰색


def cfg_to_dict(cfg: JobConfig) -> Dict[str, Any]:

    return {
        "image_wm": {
            "enabled": bool(cfg.image_wm.enabled),
            "use_multi": bool(cfg.image_wm.use_multi),
            "count": int(cfg.image_wm.count),
            "opacity": int(cfg.image_wm.opacity),
            "scale_pct": int(cfg.image_wm.scale_pct),
        },
        "text_wm": {
            "enabled": bool(cfg.text_wm.enabled),
            "text": str(cfg.text_wm.text),
            "font_key": str(cfg.text_wm.font_key),
            "size_pct": float(cfg.text_wm.size_pct),
            "opacity": int(cfg.text_wm.opacity),
            "bold": bool(cfg.text_wm.bold),
            "italic": bool(cfg.text_wm.italic),
            "underline": bool(cfg.text_wm.underline),
            "color": color_to_list(cfg.text_wm.color),
            "combine_with_image": bool(cfg.text_wm.combine_with_image), 
            "align": str(cfg.text_wm.align),  
            "bg_enabled": bool(cfg.text_wm.bg_enabled), 
            "bg_color": color_to_list(cfg.text_wm.bg_color), 
            "bg_opacity": alpha_to_opacity(cfg.text_wm.bg_opacity),  # 0-100으로 변환
            "count": int(cfg.text_wm.count), 
        },
        "meta": {
            "enabled": bool(cfg.meta.enabled),
            "template": str(cfg.meta.template),
            "font_key": str(cfg.meta.font_key),
            "size_pct": float(cfg.meta.size_pct),
            "opacity": int(cfg.meta.opacity),
            "bold": bool(cfg.meta.bold),
            "italic": bool(cfg.meta.italic),
            "underline": bool(cfg.meta.underline),
            "color": color_to_list(cfg.meta.color),
            "pos": str(cfg.meta.pos),
            "padding_px": int(cfg.meta.padding_px),
            "align": str(cfg.meta.align),  
            "bg_enabled": bool(cfg.meta.bg_enabled),  
            "bg_color": color_to_list(cfg.meta.bg_color),  
            "bg_opacity": alpha_to_opacity(cfg.meta.bg_opacity),  # 0-100으로 변환
            "logo_enabled": bool(cfg.meta.logo_enabled), 
            "logo_path": str(cfg.meta.logo_path or ""),  
            "logo_position": str(cfg.meta.logo_position),  
        },
        "band": {  
            "enabled": bool(cfg.band.enabled),
            "position": str(cfg.band.position),
            "size_px": int(cfg.band.size_px),
            "opacity": alpha_to_opacity(cfg.band.opacity),  # 0-100으로 변환
            "color": color_to_list(cfg.band.color),
            "top_enabled": bool(cfg.band.top_enabled),
            "bottom_enabled": bool(cfg.band.bottom_enabled),
        },
        "exif": {
            "mode": str(cfg.exif.mode),
            "custom_keep_keys": list(cfg.exif.custom_keep_keys or []),
        },
        "output": {
            "format": str(cfg.output.format),
            "quality": int(cfg.output.quality),
            "overwrite": bool(cfg.output.overwrite),
            "output_dir": str(cfg.output.output_dir or ""), 
            "resize_width": int(cfg.output.resize_width),  
        },
        "preview": {
            "movable": bool(cfg.preview.movable),
            "min_distance_px": int(cfg.preview.min_distance_px),
            "placement_mode": str(cfg.preview.placement_mode), 
            "fixed_anchor_img": str(cfg.preview.fixed_anchor_img),  
            "fixed_anchor_text": str(cfg.preview.fixed_anchor_text), 
        },
        "batch_placement_mode": str(cfg.batch_placement_mode),
    }
