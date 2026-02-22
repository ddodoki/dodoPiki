# services/exif_service.py

from __future__ import annotations

# === 표준 라이브러리 ===
import traceback
from dataclasses import dataclass
from typing import Dict, List, Optional

from PIL import Image

import app_meta
from domain.debug import debug_print, error_print, info_print, warning_print

try:
    import piexif  # type: ignore
    _PIEXIF_AVAILABLE = True
except Exception:
    piexif = None  # type: ignore
    _PIEXIF_AVAILABLE = False


# ========================================
# 1. 데이터 클래스
# ========================================

@dataclass(frozen=True)
class ExifPolicy:
    mode: str
    custom_keep_keys: Optional[List[str]] = None


# ========================================
# 2. Public API 
# ========================================

def build_save_kwargs_for_exif(*, src_pil_for_exif: Image.Image, policy: ExifPolicy) -> Dict:
    """EXIF 정책에 따라 저장 kwargs 빌드"""
    
    debug_print(f"[DEBUG EXIF] Policy mode: {policy.mode}", flush=True)
    
    if policy.mode == "drop_all":
        result = _build_software_only_exif()
        debug_print(f"[DEBUG EXIF] drop_all result: {result}", flush=True)
        return result

    original_exif = src_pil_for_exif.getexif()
    if not original_exif:
        debug_print(f"[DEBUG EXIF] No original EXIF found", flush=True)
        return _build_software_only_exif()

    if policy.mode == "keep_all":
        result = _build_keep_all_exif(src_pil_for_exif)
        debug_print(f"[DEBUG EXIF] keep_all result: {'exif' in result}", flush=True)
        return result

    if policy.mode == "keep_date_only":
        result = _build_date_only_exif(src_pil_for_exif)
        debug_print(f"[DEBUG EXIF] keep_date_only result: {'exif' in result}", flush=True)
        return result

    return _build_software_only_exif()


# ========================================
# 3. 내부 헬퍼
# ========================================

def _build_software_only_exif() -> dict:
    """Software 태그만 포함하는 EXIF 생성"""
    if not _PIEXIF_AVAILABLE or piexif is None:
        warning_print(f"piexif not available", flush=True)
        return {}
    
    # Software 값은 bytes여야 함
    software_value = f"{app_meta.APP_NAME} v{app_meta.APP_VERSION}".encode('utf-8')
    
    exif_dict = {
        "0th": {
            piexif.ImageIFD.Software: software_value,
        },
        "Exif": {},
        "GPS": {},
        "1st": {},
        "thumbnail": None
    }
    
    try:
        exif_bytes = piexif.dump(exif_dict)
        debug_print(f"[DEBUG] Software EXIF created: {app_meta.APP_NAME} v{app_meta.APP_VERSION}", flush=True)
        return {"exif": exif_bytes}
    except Exception as e:
        error_print(f"Failed to create software EXIF: {e}", flush=True)
        traceback.print_exc()
        return {}


def _build_date_only_exif(src: Image.Image) -> dict:
    """날짜 정보만 유지하는 EXIF 생성"""
    if not _PIEXIF_AVAILABLE or piexif is None:
        warning_print(f"piexif not available for date_only", flush=True)
        return {}
    
    try:
        exif_bytes = src.info.get("exif")
        if not exif_bytes:
            debug_print(f"[DEBUG] No EXIF bytes in source image", flush=True)
            return _build_software_only_exif()
        
        exif_dict = piexif.load(exif_bytes)
        
        new_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
        
        # DateTime (0x0132)
        if piexif.ImageIFD.DateTime in exif_dict.get("0th", {}):
            new_dict["0th"][piexif.ImageIFD.DateTime] = exif_dict["0th"][piexif.ImageIFD.DateTime]
            debug_print(f"[DEBUG] Kept DateTime", flush=True)
        
        # DateTimeOriginal (0x9003)
        if piexif.ExifIFD.DateTimeOriginal in exif_dict.get("Exif", {}):
            new_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal]
            debug_print(f"[DEBUG] Kept DateTimeOriginal", flush=True)
        
        # DateTimeDigitized (0x9004)
        if piexif.ExifIFD.DateTimeDigitized in exif_dict.get("Exif", {}):
            new_dict["Exif"][piexif.ExifIFD.DateTimeDigitized] = exif_dict["Exif"][piexif.ExifIFD.DateTimeDigitized]
            debug_print(f"[DEBUG] Kept DateTimeDigitized", flush=True)
        
        # Software 추가 (bytes)
        software_value = f"{app_meta.APP_NAME} v{app_meta.APP_VERSION}".encode('utf-8')
        new_dict["0th"][piexif.ImageIFD.Software] = software_value
        
        # 날짜가 하나도 없으면 Software만 반환
        has_dates = (
            new_dict["0th"].get(piexif.ImageIFD.DateTime) or
            new_dict["Exif"].get(piexif.ExifIFD.DateTimeOriginal) or
            new_dict["Exif"].get(piexif.ExifIFD.DateTimeDigitized)
        )
        
        if not has_dates:
            debug_print(f"[DEBUG] No date tags found, using software only", flush=True)
            return _build_software_only_exif()
        
        exif_bytes = piexif.dump(new_dict)
        debug_print(f"[DEBUG] Date + Software EXIF created", flush=True)
        return {"exif": exif_bytes}
    
    except Exception as e:
        error_print(f"Failed to create date-only EXIF: {e}", flush=True)
        traceback.print_exc()
        return _build_software_only_exif()


def _build_keep_all_exif(src: Image.Image) -> dict:
    """모든 EXIF 정보 유지"""
    if not _PIEXIF_AVAILABLE or piexif is None:
        warning_print(f"piexif not available, keeping original EXIF bytes", flush=True)
        exif_bytes = src.info.get("exif")
        return {"exif": exif_bytes} if exif_bytes else {}
    
    try:
        exif_bytes = src.info.get("exif")
        if not exif_bytes:
            debug_print(f"[DEBUG] No EXIF in source, creating software only", flush=True)
            return _build_software_only_exif()
        
        exif_dict = piexif.load(exif_bytes)
        
        if "0th" not in exif_dict:
            exif_dict["0th"] = {}
        
        # Software 추가/덮어쓰기 (bytes)
        software_value = f"{app_meta.APP_NAME} v{app_meta.APP_VERSION}".encode('utf-8')
        exif_dict["0th"][piexif.ImageIFD.Software] = software_value
        
        exif_bytes = piexif.dump(exif_dict)
        debug_print(f"[DEBUG] Keep all + Software EXIF created", flush=True)
        return {"exif": exif_bytes}
    
    except Exception as e:
        error_print(f"Failed to keep all EXIF: {e}", flush=True)
        traceback.print_exc()
        # 실패하면 원본 그대로
        exif_bytes = src.info.get("exif")
        return {"exif": exif_bytes} if exif_bytes else {}


