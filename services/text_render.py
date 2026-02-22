# services/text_render.py

from __future__ import annotations

import io
import re
from typing import Tuple

from PIL import Image, ImageDraw, ImageFont

type RGBA = tuple[int,int,int,int]

# ========================================
# Public Constants
# ========================================
MULTILINE_SPACING_DEFAULT: int = 4


def multiline_spacing_default(font_px: int | float = 0) -> int:
    """줄간격 계산 (폰트 크기 기반)"""
    try:
        px = float(font_px)
    except Exception:
        px = 0.0

    s = int(round(max(2.0, px * 0.20)))
    return max(MULTILINE_SPACING_DEFAULT, s)


# ========================================
# Public API
# ========================================

def normalize_text_from_entry(v: object) -> str:
    """텍스트 입력 정규화"""
    if v is None:
        return ""
    s = str(v)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.strip("\n")
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s


def load_font_from_bytes(
    font_bytes: bytes, 
    size: int | None = None, 
    size_px: int | None = None
) -> ImageFont.FreeTypeFont:
    """폰트 바이트에서 FreeTypeFont 로드"""
    if size_px is None:
        size_px = size
    if size_px is None:
        size_px = 24
    size_px = max(1, int(size_px))

    bio = io.BytesIO(font_bytes)
    return ImageFont.truetype(bio, size_px)


def compute_font_px_for_image(
    canvas_w: int,
    canvas_h: int,
    size_pct: float,
    base: str = "min",
    min_px: int = 8,
    max_px: int = 512,
) -> int:
    """캔버스 크기 기반 폰트 픽셀 계산"""
    w = max(1, int(canvas_w))
    h = max(1, int(canvas_h))

    try:
        pct = float(size_pct)
    except Exception:
        pct = 3.0

    if base == "w":
        ref = w
    elif base == "h":
        ref = h
    else:
        ref = min(w, h)

    px = int(round(ref * (pct / 100.0)))
    px = max(int(min_px), min(int(max_px), px))
    return px


def render_multiline_stamp_center(
    *,
    text: str,
    font: ImageFont.ImageFont,
    fillrgba: Tuple[int, int, int, int],
    outlinergba: Tuple[int, int, int, int],
    spacing: int,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    italicshear: float = 0.25,
    pad: int = 10,
    align: str = "center",
    bg_enabled: bool = False,
    bg_color: Tuple[int, int, int, int] = (0, 0, 0, 128),
) -> Image.Image:
    """
    멀티라인 텍스트 stamp 생성
    - bg_enabled: 배경 활성화
    - bg_color: 배경색 (RGBA)
    """
    lines = text.strip().split("\n")
    if not text.strip():
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    
    # 각 라인의 bbox 계산
    line_bboxes = []
    max_w = 0
    total_h = 0
    
    for i, ln in enumerate(lines):
        bbox = font.getbbox(ln)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        line_bboxes.append((w, h))
        max_w = max(max_w, w)
        total_h += h
        if i < len(lines) - 1:
            total_h += spacing
    
    # 캔버스 크기 (기울임 고려)
    canvas_w = max_w + pad * 2
    canvas_h = total_h + pad * 2
    
    if italic:
        shear_offset = int(canvas_h * italicshear)
        canvas_w += shear_offset
    
    stamp = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(stamp)
    
    # 배경 그리기
    if bg_enabled:
        draw.rectangle([(0, 0), (canvas_w, canvas_h)], fill=bg_color)
    
    y_cursor = pad
    
    for i, (ln, (lw, lh)) in enumerate(zip(lines, line_bboxes)):
        # 정렬에 따른 x 위치 계산 (기울임 오프셋 고려)
        if align == "left":
            x = pad
        elif align == "right":
            x = canvas_w - pad - lw
            if italic:
                x -= int(lh * italicshear)
        else:  # center
            x = (canvas_w - lw) // 2
        
        # 수정: 기울임/볼드/밑줄을 하나의 line_img에서 처리
        if italic or bold:
            # 임시 line_img 생성 (기울임 + 볼드)
            line_w = lw + int(lh * italicshear) if italic else lw
            line_h = lh
            line_img = Image.new("RGBA", (line_w, line_h), (0, 0, 0, 0))
            line_draw = ImageDraw.Draw(line_img)
            
            # 볼드 먼저 (오프셋 텍스트 여러 번 그리기)
            if bold:
                for dx,dy in [(0,0),(1,0),(0,1)]:
                    if dx == 0 and dy == 0:
                        continue
                    line_draw.text((dx, dy), ln, font=font, fill=fillrgba)
            
            # 기본 텍스트 (가장 위에)
            line_draw.text((0, 0), ln, font=font, fill=fillrgba)
            
            # 기울임 변환
            if italic:
                line_img = line_img.transform(
                    line_img.size,
                    Image.Transform.AFFINE,
                    (1, italicshear, 0, 0, 1, 0),
                    resample=Image.Resampling.BICUBIC,
                )
            
            # stamp에 합성
            stamp.alpha_composite(line_img, (x, y_cursor))
        else:
            # 간단한 경우: 직접 draw
            draw.text((x, y_cursor), ln, font=font, fill=fillrgba)
        
        # 밑줄 (항상 추가)
        if underline:
            underline_y = y_cursor + lh + 2
            underline_end_x = x + lw
            if italic:
                underline_end_x += int(lh * italicshear)
            draw.line([(x, underline_y), (underline_end_x, underline_y)], 
                     fill=fillrgba, width=2)
        
        y_cursor += lh + spacing
    
    return stamp

