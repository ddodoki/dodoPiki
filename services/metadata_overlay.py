# services/metadata_overlay.py

from __future__ import annotations

import datetime
import traceback
from typing import Dict, Optional, cast

from PIL import Image, ImageFont

from domain.config import JobConfig, MetaOverlaySpec
from domain.debug import debug_print, error_print, info_print, warning_print
from domain.errors import RenderError
from infra.image_utils import (
    alpha_composite_at,
    apply_exif_orientation,
    apply_opacity,
    clamp_int,
)
from services.band_render import get_band_offset
from services.text_render import (
    load_font_from_bytes,
    multiline_spacing_default,
    render_multiline_stamp_center,
)


# ========================================
# 1. EXIF 헬퍼
# ========================================

def _safe_ratio_to_str(v) -> str:
    try:
        if isinstance(v, tuple) and len(v) == 2 and v[1] != 0:
            return f"{v[0]}/{v[1]}"
        return str(v)
    except Exception:
        err = traceback.format_exc()
        print(err)
        return ""


def _get_exif_dict(pil_src: Image.Image) -> Dict:
    """
    EXIF 데이터 추출 (Exif IFD 포함)
    """
    try:
        exif = pil_src.getexif()
        if not exif:
            return {}
        
        # 기본 IFD 데이터를 딕셔너리로 변환
        result = dict(exif)
        
        # Exif IFD (34665)가 있으면 해당 데이터도 추출
        if 34665 in exif:
            try:
                exif_ifd = exif.get_ifd(34665)
                # Exif IFD의 데이터를 결과에 병합
                result.update(dict(exif_ifd))
                debug_print(f"[DEBUG] Exif IFD keys: {list(exif_ifd.keys())}", flush=True)
            except Exception as e:
                debug_print(f"[DEBUG] Failed to get Exif IFD: {e}", flush=True)
        
        return result
    except Exception:
        err = traceback.format_exc()
        print(err)
        return {}


def _exif_get_str(exif: Dict, tag_id: int) -> str:
    try:
        v = exif.get(tag_id)
        if v is None:
            return ""
        if isinstance(v, (bytes, bytearray)):
            return v.decode("utf-8", errors="ignore").strip("\x00").strip()
        return str(v)
    except Exception:
        return ""


def _exif_get_int(exif: Dict, tag_id: int) -> str:
    try:
        v = exif.get(tag_id)
        if v is None:
            return ""
        if isinstance(v, tuple) and len(v) == 2 and v[1] != 0:
            return str(int(round(v[0] / v[1])))
        if isinstance(v, (int, float, str)):
            return str(int(v))
        return ""
    except Exception:
        err = traceback.format_exc()
        print(err)
        return ""


def _exif_get_ratio(exif: Dict, tag_id: int) -> str:
    try:
        v = exif.get(tag_id)
        if v is None:
            return ""
        if isinstance(v, tuple) and len(v) == 2 and v[1] != 0:
            return f"{v[0] / v[1]:.1f}"
        return _safe_ratio_to_str(v)
    except Exception:
        err = traceback.format_exc()
        print(err)
        return ""


def _extract_meta_tokens(pil_src: Image.Image) -> Dict[str, str]:
    """
    EXIF에서 메타데이터 토큰 추출
    - EXIF tag ids (Pillow):
      Make=271, Model=272, DateTimeOriginal=36867, DateTime=306,
      FNumber=33437, ExposureTime=33434, ISOSpeedRatings=34855, FocalLength=37386
    """
    exif = _get_exif_dict(pil_src)
    
    # 디버깅: EXIF 데이터 출력
    debug_print(f"[DEBUG] All EXIF keys: {list(exif.keys())}", flush=True)
    debug_print(f"[DEBUG] ISO (34855): {exif.get(34855)}", flush=True)
    debug_print(f"[DEBUG] ExposureTime (33434): {exif.get(33434)}", flush=True)
    debug_print(f"[DEBUG] FNumber (33437): {exif.get(33437)}", flush=True)
    debug_print(f"[DEBUG] FocalLength (37386): {exif.get(37386)}", flush=True)
    
    # 제조사, 모델
    make = _exif_get_str(exif, 271)
    model = _exif_get_str(exif, 272)
    
    # 촬영 날짜/시간
    dto = _exif_get_str(exif, 36867) or _exif_get_str(exif, 306)
    
    # ISO 감도 (34855)
    iso_raw = exif.get(34855)
    iso = ""
    if iso_raw is not None:
        try:
            if isinstance(iso_raw, (tuple, list)) and len(iso_raw) > 0:
                first_val = iso_raw[0]
                if isinstance(first_val, (int, float)):
                    iso = str(int(first_val))
                else:
                    iso = str(first_val)
            elif isinstance(iso_raw, (int, float)):
                iso = str(int(iso_raw))
            else:
                iso = str(iso_raw)
            debug_print(f"[DEBUG] ISO result: {iso}", flush=True)
        except Exception as e:
            debug_print(f"[DEBUG] ISO error: {e}", flush=True)
            iso = str(iso_raw)
    else:
        debug_print(f"[DEBUG] ISO is None - checking alternative tags", flush=True)
        # 일부 카메라는 다른 태그를 사용할 수 있음
        for alt_tag in [34867, 41495]:  # 대체 ISO 태그들
            alt_val = exif.get(alt_tag)
            if alt_val is not None:
                debug_print(f"[DEBUG] Found ISO at tag {alt_tag}: {alt_val}", flush=True)
                try:
                    iso = str(int(alt_val))
                    break
                except Exception:
                    pass
    
    # 노출시간 (33434 = ExposureTime)
    sec_raw = exif.get(33434)
    sec = ""
    if sec_raw is not None:
        debug_print(f"[DEBUG] sec_raw type: {type(sec_raw)}, value: {sec_raw}", flush=True)
        try:
            if isinstance(sec_raw, tuple) and len(sec_raw) == 2:
                numerator = sec_raw[0]
                denominator = sec_raw[1]
                if isinstance(numerator, (int, float)) and isinstance(denominator, (int, float)) and denominator != 0:
                    # 분수 형태 그대로 출력
                    sec = f"{int(numerator)}/{int(denominator)}s"
                else:
                    sec = _safe_ratio_to_str(sec_raw)
            elif isinstance(sec_raw, (int, float)):
                # float 값인 경우 분수로 변환
                sec_val = float(sec_raw)
                if sec_val >= 1:
                    # 1초 이상이면 그냥 초로 표시
                    sec = f"{sec_val:.1f}s"
                else:
                    # 1초 미만이면 1/x 형태로 변환
                    # 예: 0.0015748... -> 1/635
                    denominator_calc = int(round(1.0 / sec_val))
                    sec = f"1/{denominator_calc}s"
            else:
                # 다른 타입이면 문자열로 변환
                sec_val_str = str(sec_raw)
                try:
                    sec_val_float = float(sec_val_str)
                    if sec_val_float >= 1:
                        sec = f"{sec_val_float:.1f}s"
                    else:
                        denominator_calc = int(round(1.0 / sec_val_float))
                        sec = f"1/{denominator_calc}s"
                except Exception:
                    sec = sec_val_str
            
            debug_print(f"[DEBUG] Sec result: {sec}", flush=True)
        except Exception as e:
            debug_print(f"[DEBUG] Sec error: {e}", flush=True)
            traceback.print_exc()
            sec = str(sec_raw)
    else:
        debug_print(f"[DEBUG] ExposureTime is None", flush=True)
    
    # F-stop (33437 = FNumber)
    fnum_raw = exif.get(33437)
    fnum = ""
    if fnum_raw is not None:
        try:
            if isinstance(fnum_raw, tuple) and len(fnum_raw) == 2:
                numerator = fnum_raw[0]
                denominator = fnum_raw[1]
                if isinstance(numerator, (int, float)) and isinstance(denominator, (int, float)) and denominator != 0:
                    fnum = f"{float(numerator) / float(denominator):.1f}"
                else:
                    fnum = _safe_ratio_to_str(fnum_raw)
            elif isinstance(fnum_raw, (int, float)):
                fnum = f"{float(fnum_raw):.1f}"
            else:
                fnum = _safe_ratio_to_str(fnum_raw)
            debug_print(f"[DEBUG] F-number result: {fnum}", flush=True)
        except Exception as e:
            debug_print(f"[DEBUG] F-number error: {e}", flush=True)
            fnum = _safe_ratio_to_str(fnum_raw)
    else:
        debug_print(f"[DEBUG] FNumber is None", flush=True)
    
    # 초점거리 (35mm 환산)
    dist_raw = exif.get(41989)  # FocalLengthIn35mmFilm
    dist = ""
    if dist_raw is not None:
        try:
            if isinstance(dist_raw, (int, float)):
                dist = f"{int(dist_raw)}mm"  # 자연수로 변환
            elif isinstance(dist_raw, tuple) and len(dist_raw) == 2:
                numerator = dist_raw[0]
                denominator = dist_raw[1]
                if isinstance(numerator, (int, float)) and isinstance(denominator, (int, float)) and denominator != 0:
                    dist = f"{int(round(float(numerator) / float(denominator)))}mm"  # 자연수로 반올림
                else:
                    dist = _safe_ratio_to_str(dist_raw)
            else:
                # ===== 여기 수정 =====
                try:
                    dist = f"{int(float(str(dist_raw)))}mm"  # str로 변환 후 int
                except (ValueError, TypeError):
                    dist = str(dist_raw) + "mm"  # 변환 실패 시 문자열로
            debug_print(f"[DEBUG] 35mm focal length result: {dist}", flush=True)
        except Exception as e:
            debug_print(f"[DEBUG] 35mm focal length error: {e}", flush=True)
            dist = _safe_ratio_to_str(dist_raw)
    else:
        # 35mm 환산 값이 없으면 실제 초점거리 사용 (fallback)
        debug_print(f"[DEBUG] FocalLengthIn35mmFilm is None, using actual FocalLength", flush=True)
        dist_raw = exif.get(37386)  # FocalLength
        if dist_raw is not None:
            try:
                if isinstance(dist_raw, tuple) and len(dist_raw) == 2:
                    numerator = dist_raw[0]
                    denominator = dist_raw[1]
                    if isinstance(numerator, (int, float)) and isinstance(denominator, (int, float)) and denominator != 0:
                        dist = f"{int(round(float(numerator) / float(denominator)))}mm"  # 자연수로 반올림
                    else:
                        dist = _safe_ratio_to_str(dist_raw)
                elif isinstance(dist_raw, (int, float)):
                    dist = f"{int(round(float(dist_raw)))}mm"  # 자연수로 변환
                else:
                    # ===== 여기도 수정 =====
                    try:
                        dist = f"{int(float(str(dist_raw)))}mm"
                    except (ValueError, TypeError):
                        dist = str(dist_raw) + "mm"
                debug_print(f"[DEBUG] Actual focal length result: {dist}", flush=True)
            except Exception as e:
                debug_print(f"[DEBUG] Focal length error: {e}", flush=True)
                dist = _safe_ratio_to_str(dist_raw)
    
    # date normalize (시간, 분 포함)
    date_out = dto
    try:
        if dto and len(dto) >= 19:
            dt = datetime.datetime.strptime(dto, "%Y:%m:%d %H:%M:%S")
            date_out = dt.strftime("%Y-%m-%d %H:%M")
        elif dto and len(dto) >= 10 and ":" in dto[:10]:
            d = datetime.datetime.strptime(dto.split(" ")[0], "%Y:%m:%d").date()
            date_out = d.isoformat()
    except Exception:
        err = traceback.format_exc()
        print(err)
        pass
    
    result = {
        "manufactur": make,
        "body": model,
        "date": date_out,
        "iso": iso,
        "sec": sec,
        "f": fnum,
        "dist": dist,
    }
    
    debug_print(f"[DEBUG] Final tokens: {result}", flush=True)
    return result


# ========================================
# 2. 템플릿/렌더링 헬퍼
# ========================================

def _apply_template(template: str, tokens: Dict[str, str]) -> str:
    """템플릿에 토큰 치환"""
    out = str(template or "")
    for k, v in tokens.items():
        out = out.replace("{" + k + "}", str(v or ""))
    return out.strip()


# ========================================
# 3. 로고 결합
# ========================================

def _combine_logo(stamp: Image.Image, logo_path: str, *, pos: str, gap: int = 10) -> Image.Image:
    """스탬프와 로고 결합"""
    debug_print(f"[DEBUG _combine_logo] INPUT stamp size: {stamp.size}", flush=True)
    
    try:
        logo = Image.open(logo_path)
        logo = apply_exif_orientation(logo)
        logo = logo.convert("RGBA")
        debug_print(f"[DEBUG _combine_logo] Original logo size: {logo.size}", flush=True)
    except Exception as e:
        debug_print(f"[DEBUG _combine_logo] Failed to load logo: {e}", flush=True)
        return stamp
    
    stamp = stamp.convert("RGBA")
    gap = max(0, int(gap))
    
    # 로고 크기를 스탬프 높이에 맞춤
    target_h = stamp.height  # 배경이 포함된 최종 높이
    debug_print(f"[DEBUG _combine_logo] Target height: {target_h}", flush=True)
    
    if logo.height > 0 and logo.height != target_h:
        ratio = target_h / logo.height
        target_w = max(1, int(round(logo.width * ratio)))
        logo = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        debug_print(f"[DEBUG _combine_logo] Logo resized to {logo.size} (ratio: {ratio:.3f})", flush=True)
    
    if pos == "left":
        combined_h = max(logo.height, stamp.height)
        combined_w = logo.width + gap + stamp.width
        out = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        logo_y = (combined_h - logo.height) // 2
        stamp_y = (combined_h - stamp.height) // 2
        
        out.alpha_composite(logo, (0, logo_y))
        out.alpha_composite(stamp, (logo.width + gap, stamp_y))
        
        debug_print(f"[DEBUG _combine_logo] OUTPUT combined size: {out.size}", flush=True)
        return out
        
    elif pos == "right":
        combined_h = max(stamp.height, logo.height)
        combined_w = stamp.width + gap + logo.width
        out = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        stamp_y = (combined_h - stamp.height) // 2
        logo_y = (combined_h - logo.height) // 2
        
        out.alpha_composite(stamp, (0, stamp_y))
        out.alpha_composite(logo, (stamp.width + gap, logo_y))
        
        debug_print(f"[DEBUG _combine_logo] OUTPUT combined size: {out.size}", flush=True)
        return out
        
    elif pos == "top":
        combined_w = max(logo.width, stamp.width)
        combined_h = logo.height + gap + stamp.height
        out = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        logo_x = (combined_w - logo.width) // 2
        stamp_x = (combined_w - stamp.width) // 2
        
        out.alpha_composite(logo, (logo_x, 0))
        out.alpha_composite(stamp, (stamp_x, logo.height + gap))
        
        debug_print(f"[DEBUG _combine_logo] OUTPUT combined size: {out.size}", flush=True)
        return out
        
    else:  # bottom
        combined_w = max(stamp.width, logo.width)
        combined_h = stamp.height + gap + logo.height
        out = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        stamp_x = (combined_w - stamp.width) // 2
        logo_x = (combined_w - logo.width) // 2
        
        out.alpha_composite(stamp, (stamp_x, 0))
        out.alpha_composite(logo, (logo_x, stamp.height + gap))
        
        debug_print(f"[DEBUG _combine_logo] OUTPUT combined size: {out.size}", flush=True)
        return out


def _combine_text_and_logo(
    text_stamp: Image.Image,
    logo_stamp: Image.Image,
    position: str,
) -> Image.Image:
    """
    텍스트와 로고를 결합
    position: "left" | "right" | "top" | "bottom"
    """
    text_w, text_h = text_stamp.size
    logo_w, logo_h = logo_stamp.size
    
    spacing = 10  # 텍스트와 로고 사이 간격
    
    # 디버깅
    debug_print(f"[DEBUG] text_stamp size: {text_w}x{text_h}", flush=True)
    debug_print(f"[DEBUG] logo_stamp size: {logo_w}x{logo_h}", flush=True)
    
    if position == "left":
        # 로고 왼쪽, 텍스트 오른쪽
        # 높이를 정확히 맞춤 - 둘 중 큰 값 사용
        combined_h = max(logo_h, text_h)
        combined_w = logo_w + spacing + text_w
        combined = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        # 수직 중앙 정렬 (정수 나눗셈으로 픽셀 정확도 보장)
        logo_y = (combined_h - logo_h) // 2
        text_y = (combined_h - text_h) // 2
        
        combined.alpha_composite(logo_stamp, (0, logo_y))
        combined.alpha_composite(text_stamp, (logo_w + spacing, text_y))
        
    elif position == "right":
        # 텍스트 왼쪽, 로고 오른쪽
        combined_h = max(text_h, logo_h)
        combined_w = text_w + spacing + logo_w
        combined = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        text_y = (combined_h - text_h) // 2
        logo_y = (combined_h - logo_h) // 2
        
        combined.alpha_composite(text_stamp, (0, text_y))
        combined.alpha_composite(logo_stamp, (text_w + spacing, logo_y))
        
    elif position == "top":
        # 로고 위, 텍스트 아래
        combined_w = max(logo_w, text_w)
        combined_h = logo_h + spacing + text_h
        combined = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        logo_x = (combined_w - logo_w) // 2
        text_x = (combined_w - text_w) // 2
        
        combined.alpha_composite(logo_stamp, (logo_x, 0))
        combined.alpha_composite(text_stamp, (text_x, logo_h + spacing))
        
    else:  # "bottom"
        # 텍스트 위, 로고 아래
        combined_w = max(text_w, logo_w)
        combined_h = text_h + spacing + logo_h
        combined = Image.new("RGBA", (combined_w, combined_h), (0, 0, 0, 0))
        
        text_x = (combined_w - text_w) // 2
        logo_x = (combined_w - logo_w) // 2
        
        combined.alpha_composite(text_stamp, (text_x, 0))
        combined.alpha_composite(logo_stamp, (logo_x, text_h + spacing))
    
    debug_print(f"[DEBUG] combined size: {combined.size}", flush=True)
    return combined


# ========================================
# 4. Public API 
# ========================================

def render_metadata_overlay(
    *,
    base: Image.Image,
    src_path: str,
    cfg: JobConfig,
    font_bytes_map: Dict[str, bytes],
) -> Image.Image:
    """메타데이터 오버레이 렌더링 (로고 포함)"""
    if not cfg.meta.enabled:
        return base

    # 원본 이미지에서 EXIF 읽기
    try:
        pil_src = Image.open(src_path)
    except Exception as exc:
        warning_print(f"Failed to open source for EXIF: {exc}")
        return base
    
    # 밴드 오프셋 계산
    top_offset, bottom_offset = get_band_offset(cfg.band)
    
    # 메타데이터 텍스트 렌더링
    result = add_metadata_overlay_with_logo(
        font_bytes_map=font_bytes_map,
        basergba=base,
        meta=cfg.meta,
        pil_src_for_exif=pil_src,
        band_top_offset=top_offset,
        band_bottom_offset=bottom_offset,
        logo_path=cfg.meta_logo_path,
    )
    
    return result


def add_metadata_overlay_with_logo(
    *,
    font_bytes_map: Dict[str, bytes],
    basergba: Image.Image,
    meta: MetaOverlaySpec,
    pil_src_for_exif: Image.Image,
    band_top_offset: int,
    band_bottom_offset: int,
    logo_path: Optional[str],
) -> Image.Image:
    #메타데이터 오버레이 + 로고 추가
    if not meta.enabled:
        return basergba

    tokens = _extract_meta_tokens(pil_src_for_exif)
    text = _apply_template(meta.template, tokens)
    if not text.strip():
        return basergba

    w, h = basergba.size
    font_px = clamp_int(int(round(min(w, h) * (float(meta.size_pct) / 100.0))), 8, 220)

    font_bytes = font_bytes_map.get(meta.font_key)
    if not font_bytes:
        raise RenderError(f"Font '{meta.font_key}' not found in font_bytes_map")

    try:
        font = load_font_from_bytes(font_bytes, size=font_px)
    except Exception as exc:
        raise RenderError(f"Metadata font load failed: {exc!r}") from exc

    spacing = multiline_spacing_default(font_px)
    fill = meta.color.to_rgba(255)
    outline = (0, 0, 0, 0)

    try:
        text_stamp = render_multiline_stamp_center(
            text=text,
            font=cast(ImageFont.ImageFont, font),
            fillrgba=fill,
            outlinergba=outline,
            spacing=spacing,
            bold=meta.bold,
            italic=meta.italic,
            underline=meta.underline,
            italicshear=0.25,
            pad=max(10, font_px // 3),
            align=meta.align,
            bg_enabled=meta.bg_enabled,
            bg_color=meta.bg_color.to_rgba(meta.bg_opacity),
        )
    except Exception as exc:
        raise RenderError(f"Metadata text render failed: {exc!r}") from exc

    text_stamp = apply_opacity(text_stamp, int(meta.opacity))
    
    # 로고 로드 및 리사이즈
    logo_stamp = None
    if meta.logo_enabled and logo_path:
        try:
            logo_img = Image.open(logo_path)
            from infra.image_utils import apply_exif_orientation
            logo_img = apply_exif_orientation(logo_img)
            logo_img = logo_img.convert("RGBA")
            
            # ===== 텍스트 높이에 정확히 맞춤 =====
            logo_target_h = text_stamp.height  # 405
            logo_ratio = logo_target_h / logo_img.height
            logo_target_w = max(1, int(round(logo_img.width * logo_ratio)))
            
            # 리사이즈 실행
            logo_stamp = logo_img.resize((logo_target_w, logo_target_h), Image.Resampling.LANCZOS)
            
            # 로고에도 텍스트와 동일한 투명도 적용
            logo_stamp = apply_opacity(logo_stamp, int(meta.opacity))
            
            debug_print(f"[DEBUG] Logo resized from {logo_img.size} to {logo_stamp.size}", flush=True)
            debug_print(f"[DEBUG] Text stamp size: {text_stamp.size}", flush=True)
            debug_print(f"[DEBUG] Heights match: {logo_stamp.height == text_stamp.height}", flush=True)
            
        except Exception as e:
            warning_print(f"Failed to load metadata logo: {e}", flush=True)
            traceback.print_exc()
            logo_stamp = None
    
    # 텍스트 + 로고 합성
    if logo_stamp:
        combined_stamp = _combine_text_and_logo(text_stamp, logo_stamp, meta.logo_position)
    else:
        combined_stamp = text_stamp
    
    pad = clamp_int(int(meta.padding_px), 0, 300)

    # 위치 계산 (밴드 오프셋 반영)
    if meta.pos == "TL":
        x = pad
        y = pad + band_top_offset
    elif meta.pos == "TR":
        x = max(pad, w - combined_stamp.width - pad)
        y = pad + band_top_offset
    elif meta.pos == "BL":
        x = pad
        y = max(pad, h - combined_stamp.height - pad - band_bottom_offset)
    else:  # "BR"
        x = max(pad, w - combined_stamp.width - pad)
        y = max(pad, h - combined_stamp.height - pad - band_bottom_offset)

    return alpha_composite_at(basergba, combined_stamp, x, y)

