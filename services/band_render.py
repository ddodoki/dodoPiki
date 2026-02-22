# services/band_render.py

from __future__ import annotations

from PIL import Image, ImageDraw

from domain.config import BandSpec


# ========================================
# 1. 밴드 렌더링
# ========================================

def apply_band(img: Image.Image, band: BandSpec) -> Image.Image:
    """
    이미지에 밴드 적용
    - inside: 이미지 내부에 밴드 오버레이 (투명도 적용)
    - outside: 이미지 확장해서 밴드 추가
    """
    if not band.enabled:
        return img
    
    if not band.top_enabled and not band.bottom_enabled:
        return img
    
    # RGBA 변환 (투명도 처리 위해)
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    
    w, h = img.size
    band_h = int(band.size_px)
    band_color = band.color.to_rgba(band.opacity)
    
    if band.position == "inside":
        # 내부 밴드: 반투명 레이어 오버레이
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        
        if band.top_enabled:
            draw.rectangle([(0, 0), (w, band_h)], fill=band_color)
        
        if band.bottom_enabled:
            draw.rectangle([(0, h - band_h), (w, h)], fill=band_color)
        
        # 원본 이미지 위에 오버레이 합성
        out = Image.alpha_composite(img, overlay)
        return out
    
    else:  # outside
        # 외부 밴드: 이미지 확장
        extra_top = band_h if band.top_enabled else 0
        extra_bottom = band_h if band.bottom_enabled else 0
        
        new_h = h + extra_top + extra_bottom
        out = Image.new("RGBA", (w, new_h), (0, 0, 0, 0))
        
        # 밴드 그리기
        draw = ImageDraw.Draw(out)
        
        if band.top_enabled:
            draw.rectangle([(0, 0), (w, band_h)], fill=band_color)
        
        if band.bottom_enabled:
            draw.rectangle([(0, new_h - band_h), (w, new_h)], fill=band_color)
        
        # 원본 이미지 중앙 배치
        out.paste(img, (0, extra_top))
        
        return out


# ========================================
# 2. 밴드 오프셋 계산
# ========================================

def get_band_offset(band: BandSpec) -> tuple[int, int]:
    """
    밴드로 인한 오프셋 계산
    Returns: (top_offset, bottom_offset)
    """
    if not band.enabled:
        return (0, 0)
    
    if band.position == "inside":
        return (0, 0)  # 내부 밴드는 오프셋 없음
    
    # outside 모드
    top_offset = band.size_px if band.top_enabled else 0
    bottom_offset = band.size_px if band.bottom_enabled else 0
    
    return (top_offset, bottom_offset)

