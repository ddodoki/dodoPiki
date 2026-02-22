# infra/paths.py

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from domain.debug import error_print, info_print, warning_print


# ========================================
# 경로 관리 함수
# ========================================

def exe_dir() -> Path:
    """실행 파일이 있는 폴더 (onedir 배포 시 루트)"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(os.getcwd()).resolve()


def lib_dir() -> Path:
    """PyInstaller --onedir --contents-directory lib 폴더"""
    return exe_dir() / "lib"


def app_data_dir() -> Path:
    """ 애플리케이션 데이터 저장 폴더 (설정/기록 등)"""
    if getattr(sys, "frozen", False):
        # 빌드된 환경: lib/app 폴더 사용
        data_dir = lib_dir() / "app"
    else:
        # 개발 환경: 프로젝트 루트의 .dodoPiki 폴더
        data_dir = Path(__file__).parent.parent / ".dodoPiki"
    
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir
   

def ensure_license_in_exe_dir() -> None:
    """lib/Licenses를 exe_dir/Licenses로 복사 (빌드 환경에서만)"""
    
    if not getattr(sys, 'frozen', False):
        # 개발 환경에서는 실행 안 함
        return
    
    dst = exe_dir() / "Licenses"
    if dst.exists():
        info_print(f"Licenses folder already exists", flush=True)
        return
    
    src = lib_dir() / "Licenses"
    if not src.exists():
        warning_print(f"Source Licenses folder not found: {src}", flush=True)
        return
    
    try:
        shutil.copytree(src, dst, dirs_exist_ok=True)
        info_print(f"Licenses folder copied to: {dst}", flush=True)
    except Exception as e:
        error_print(f"Failed to copy Licenses: {e}", flush=True)


def get_icon_path() -> Path:
    """ 아이콘 파일 경로 반환"""
    if getattr(sys, "frozen", False):
        # 빌드 환경: lib/app/icon.ico
        icon = lib_dir() / "app" / "icon.ico"
        if icon.exists():
            return icon
        
        # 대체: exe와 같은 폴더
        icon = exe_dir() / "icon.ico"
        if icon.exists():
            return icon
    else:
        # 개발 환경: 프로젝트 루트
        icon = Path(__file__).parent.parent / "icon.ico"
        if icon.exists():
            return icon
    
    return Path()


def get_logo_path() -> Path:
    """ 로고 파일 경로 반환"""
    if getattr(sys, "frozen", False):
        # 빌드 환경: lib/app/logo.png
        logo = lib_dir() / "app" / "logo.png"
        if logo.exists():
            return logo
        
        # 대체: exe와 같은 폴더
        logo = exe_dir() / "logo.png"
        if logo.exists():
            return logo
    else:
        # 개발 환경: 프로젝트 루트
        logo = Path(__file__).parent.parent / "logo.png"
        if logo.exists():
            return logo
    
    return Path()
