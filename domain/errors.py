# domian/errors.py

from __future__ import annotations


# ========================================
# 예외 계층
# ========================================

class AppError(RuntimeError):
    pass


class ValidationError(AppError):
    pass


class PlacementError(AppError):
    pass


class RenderError(AppError):
    pass


class RepoError(AppError):
    pass

