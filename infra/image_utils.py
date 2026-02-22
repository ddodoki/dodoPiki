# infra/image_utils.py

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import random
import re
import sys
import traceback
from typing import List, Optional, Tuple

import piexif
from PIL import Image, ImageOps

from domain.debug import debug_print, error_print, info_print, warning_print
from domain.entities import Rgb
from infra.paths import app_data_dir, exe_dir

# ========================================
# EXIF 회전 처리 (우선순위: 상단 배치)
# ========================================

def get_exif_orientation(img: Image.Image) -> int:
    """EXIF orientation 값 추출"""
    try:
        exif = img.getexif()
        if exif:
            orientation = exif.get(274, 1)  # 274 = Orientation tag
            return orientation
    except:
        pass
    return 1


def open_image_preserve_orientation(path: str) -> tuple[Image.Image, int]:
    """
    이미지를 열되 EXIF orientation은 메타데이터로만 보존
    
    Returns:
        (img, orientation): 원본 픽셀 이미지, orientation 값
    """
    img = Image.open(path)
    orientation = get_exif_orientation(img)
    
    # 픽셀 회전 하지 않음 (메타데이터만 읽기)
    debug_print(f"[EXIF] Opened image: {img.size}, orientation={orientation}")
    return img, orientation


def apply_exif_orientation(img: Image.Image) -> Image.Image:
    """
    EXIF 회전 적용 (미리보기/렌더링용)
    - 픽셀 회전 적용
    - EXIF 회전값 제거
    """
    try:
        return ImageOps.exif_transpose(img)
    except Exception:
        err = traceback.format_exc()
        print(err)
        return img


def save_with_preserved_orientation(
    img_original_pixels: Image.Image,
    path: str,
    original_orientation: int,
    format: str,
    **save_kwargs
) -> None:
    """
    이미지를 저장 - Orientation은 항상 1(정상)로 설정
    """
    
    exif_bytes = save_kwargs.get('exif')
    
    if exif_bytes:
        try:
            # piexif로 파싱 (안전)
            exif_dict = piexif.load(exif_bytes)
            
            # Orientation을 1(정상)로 강제
            if "0th" not in exif_dict:
                exif_dict["0th"] = {}
            exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
            
            # 다시 bytes로 변환
            save_kwargs['exif'] = piexif.dump(exif_dict)
            print(f"[EXIF] Original orientation={original_orientation}, saved as 1 (pixels rotated)")
            
        except Exception as e:
            print(f"[EXIF] Failed to reset orientation: {e}")
            # 에러 시 EXIF 제거 (안전)
            save_kwargs.pop('exif', None)
    
    # 저장
    img_original_pixels.save(path, format=format, **save_kwargs)
    print(f"[EXIF] File saved: {path}")




# ========================================
# 기본 유틸리티 함수
# ========================================

def clamp_int(v: int, lo: int, hi: int) -> int:
    """정수 값을 범위 내로 제한"""
    try:
        v2 = int(v)
    except Exception:
        err = traceback.format_exc()
        print(err)
        v2 = int(lo)
    return max(int(lo), min(int(hi), int(v2)))


def is_supported_image(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    # HEIC/HEIF 미지원으로 명시 제외
    UNSUPPORTED = {".heic", ".heif"}
    SUPPORTED = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}
    return ext in SUPPORTED and ext not in UNSUPPORTED


def apply_opacity(im_rgba: Image.Image, opacity_pct: int) -> Image.Image:
    """이미지 투명도 적용 (0~100%)"""
    opacity_pct = clamp_int(opacity_pct, 0, 100)
    if opacity_pct >= 100:
        return im_rgba
    r, g, b, a = im_rgba.split()
    a = a.point(lambda p: int(p * opacity_pct / 100.0))
    return Image.merge("RGBA", (r, g, b, a))


def alpha_composite_at(base_rgba: Image.Image, overlay_rgba: Image.Image, x: int, y: int) -> Image.Image:
    """overlay를 base의 (x, y) 위치에 합성"""
    tmp = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    tmp.paste(overlay_rgba, (int(x), int(y)), overlay_rgba)
    return Image.alpha_composite(base_rgba, tmp)


def resize_if_needed(img: Image.Image, target_width: int) -> Image.Image:
    """
    target_width가 0이 아니고 원본보다 작으면 리사이즈
    비율 유지
    """
    if target_width <= 0:
        return img
    
    w, h = img.size
    
    # 원본보다 크거나 같으면 리사이즈 안 함
    if target_width >= w:
        return img
    
    # 비율 계산
    ratio = target_width / w
    new_h = int(h * ratio)
    
    return img.resize((target_width, new_h), Image.Resampling.LANCZOS)


# ========================================
# 배치 관련 유틸리티
# ========================================

def rects_intersect(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> bool:
    """두 사각형의 겹침 여부 확인"""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return not (ax2 <= bx1 or bx2 <= ax1 or ay2 <= by1 or by2 <= ay1)


def place_non_overlapping(
    canvas_w: int,
    canvas_h: int,
    box_w: int,
    box_h: int,
    count: int,
    *,
    existing: Optional[List[Tuple[int, int, int, int]]] = None,
    max_tries_per_item: int = 8000,
) -> List[Tuple[int, int]]:
    """
    겹치지 않게 박스 배치
    
    Returns:
        [(x, y), ...] 좌표 리스트
    """
    placed = list(existing) if existing else []
    out: List[Tuple[int, int]] = []
    max_x = max(0, int(canvas_w) - int(box_w))
    max_y = max(0, int(canvas_h) - int(box_h))

    for _ in range(int(count)):
        chosen = (0, 0)
        ok = False
        for _t in range(int(max_tries_per_item)):
            x = random.randint(0, max_x) if max_x > 0 else 0
            y = random.randint(0, max_y) if max_y > 0 else 0
            cand = (x, y, x + box_w, y + box_h)
            if all(not rects_intersect(cand, r) for r in placed):
                chosen = (x, y)
                placed.append(cand)
                ok = True
                break
        if not ok:
            x = random.randint(0, max_x) if max_x > 0 else 0
            y = random.randint(0, max_y) if max_y > 0 else 0
            chosen = (x, y)
            placed.append((x, y, x + box_w, y + box_h))
        out.append(chosen)

    return out


def is_heic_format(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    return ext in (".heic", ".heif")


def open_image_safe(
    path: str,
    auto_convert_heic: bool = True,   # 파라미터는 호환성 유지
    apply_orientation: bool = True,
) -> tuple[Image.Image, dict]:
    """
    이미지 안전하게 열기
    HEIC/HEIF는 미지원 (RuntimeError 발생)
    """
    meta = {"is_heic": False}

    # HEIC 즉시 차단
    if is_heic_format(path):
        raise RuntimeError(
            "HEIC/HEIF 파일은 현재 지원되지 않습니다.\n"
            "JPG, PNG, WEBP 형식으로 변환 후 사용해 주세요."
        )

    img = Image.open(path)
    if apply_orientation:
        img = apply_exif_orientation(img)

    return img, meta


def get_file_size_mb(path: str) -> float:
    """파일 크기 (MB) 반환"""
    return os.path.getsize(path) / (1024 * 1024)


def sanitize_filename(name: str, max_length: int = 100) -> str:
    """
    안전한 파일명 생성
    
    Args:
        name: 원본 파일명
        max_length: 최대 길이 (기본 100자, 확장자 포함)
    
    Returns:
        정리된 파일명
    
    Examples:
        >>> sanitize_filename('photo<>:test.jpg')
        'photo___test.jpg'
    """

    # 파일명과 확장자 분리
    stem = Path(name).stem
    ext = Path(name).suffix
    
    # 위험한 문자 제거/대체 (Windows + Unix 호환)
    unsafe_chars = r'[<>:"/\\|?*\x00-\x1f]'
    safe_stem = re.sub(unsafe_chars, '_', stem)
    
    # 연속 공백/언더스코어 정리
    safe_stem = re.sub(r'[ _]+', '_', safe_stem)
    
    # 앞뒤 공백/언더스코어/마침표 제거
    safe_stem = safe_stem.strip(' _.')
    
    # 빈 파일명 방지
    if not safe_stem:
        safe_stem = 'unnamed'
    
    # 길이 제한 (확장자 길이 고려)
    max_stem_length = max_length - len(ext)
    if len(safe_stem) > max_stem_length:
        safe_stem = safe_stem[:max_stem_length]
        safe_stem = safe_stem.rstrip('_.')  # 잘린 끝 정리
    
    result = f"{safe_stem}{ext}"
    
    return result


# ========================================
# 썸네일 캐시
# ========================================

def get_cache_dir() -> Path:
    """캐시 디렉토리 반환 (빌드/개발 환경 호환)"""
    data_dir = app_data_dir()  # 기존 app_data_dir 사용
    
    if getattr(sys, 'frozen', False):
        # 빌드 환경: exe/lib/app/cache
        cache_dir = Path(exe_dir()) / "lib" / "app" / "cache"
    else:
        # 개발 환경: .dodoPiki/cache
        cache_dir = data_dir / "cache"
    
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def get_thumb_cache_path(image_path: str, thumb_size: Tuple[int, int] = (64, 64)) -> Path:
    """
    썸네일 캐시 파일 경로 계산
    
    Args:
        image_path: 원본 이미지 경로
        thumb_size: 썸네일 크기 (64x64 기본)
    
    Returns:
        캐시 파일 경로 (e.g. thumb_abc123.png)
    """
    # 파일 경로 해시 생성
    hash_obj = hashlib.md5(image_path.encode('utf-8'))
    hash_hex = hash_obj.hexdigest()
    
    cache_dir = get_cache_dir()
    return cache_dir / f"thumb_{hash_hex[:8]}.png"


def generate_thumb_cache(image_path: str, thumb_size: Tuple[int, int] = (64, 64)) -> Optional[bytes]:
    """
    썸네일 생성 - 투명 배경 PNG!
    """
    try:
        img, _ = open_image_safe(image_path, apply_orientation=True)
        
        thumb_w, thumb_h = thumb_size
        
        # 1. 비율 유지 썸네일 (가로/세로 최대)
        img.thumbnail(thumb_size, Image.Resampling.LANCZOS)
        
        # 2. 투명 캔버스 생성 (RGBA)
        canvas = Image.new('RGBA', thumb_size, (0, 0, 0, 0))  # 투명!
        
        # 3. 중앙에 붙여넣기 (paste)
        paste_x = (thumb_w - img.width) // 2
        paste_y = (thumb_h - img.height) // 2
        canvas.paste(img.convert('RGBA'), (paste_x, paste_y), img.convert('RGBA'))  # 알파 채널 유지
        
        # 4. PNG 저장 (투명성 보존)
        cache_path = get_thumb_cache_path(image_path, thumb_size)
        canvas.save(cache_path, 'PNG', optimize=True)
        
        # 바이트 반환
        img_bytes = io.BytesIO()
        canvas.save(img_bytes, 'PNG')
        return img_bytes.getvalue()
        
    except Exception as e:
        print(f"[THUMB] Failed: {image_path}: {e}")
        return None


def load_thumb_cache(image_path: str, thumb_size: Tuple[int, int] = (64, 64)) -> Optional[bytes]:
    """
    캐시된 썸네일 로드
    
    Args:
        image_path: 원본 이미지 경로
        thumb_size: 썸네일 크기
    
    Returns:
        PNG 바이트 데이터 또는 None
    """
    cache_path = get_thumb_cache_path(image_path, thumb_size)
    
    if cache_path.exists():
        try:
            with open(cache_path, 'rb') as f:
                return f.read()
        except Exception:
            pass
    
    return None


def get_thumbnail_bytes(image_path: str, thumb_size: Tuple[int, int] = (64, 64)) -> Optional[bytes]:
    """
    썸네일 바이트 반환 (캐시 우선)
    
    Args:
        image_path: 원본 이미지 경로
        thumb_size: 썸네일 크기
    
    Returns:
        PNG 바이트 데이터 (QPixmap 로드용)
    """
    # 1. 캐시 확인
    cached = load_thumb_cache(image_path, thumb_size)
    if cached:
        return cached
    
    # 2. 새로 생성 후 캐시
    return generate_thumb_cache(image_path, thumb_size)

