# domian/debug.py

from __future__ import annotations

import time
from contextlib import contextmanager

import app_meta


# ========================================
# 디버그/로깅 함수
# ========================================

@contextmanager
def timer(name: str):
    """타이머 컨텍스트 매니저"""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        debug_print(f"[{name}] {elapsed*1000:.1f}ms")


def debug_print(*args, **kwargs):
    """디버그 모드일 때만 출력"""
    if app_meta.DEBUG:
        print(*args, **kwargs)


def info_print(*args, **kwargs):
    """항상 출력 (INFO 레벨)"""
    print("[INFO]", *args, **kwargs)


def warning_print(*args, **kwargs):
    """항상 출력 (WARNING 레벨)"""
    print("[WARNING]", *args, **kwargs)


def error_print(*args, **kwargs):
    """항상 출력 (ERROR 레벨)"""
    print("[ERROR]", *args, **kwargs)
