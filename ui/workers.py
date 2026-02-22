from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass
from typing import Callable, Optional, Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from domain.debug import debug_print, error_print, info_print, warning_print

@dataclass(frozen=True)
class WorkerResult:
    ok: bool
    payload: Any
    error: Optional[str] = None


class WorkerSignals(QObject):
    finished = Signal(object)   # WorkerResult
    progress = Signal(object)   # any payload
    error = Signal(str)


class RunnableWorker(QRunnable):
    def __init__(self, fn: Callable[[WorkerSignals], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = WorkerSignals()
        self._should_abort = False

    def abort(self) -> None:
        """Worker 중단 요청"""
        self._should_abort = True


    @Slot()
    def run(self) -> None:
        result = None
        
        try:
            # 작업 실행
            payload = self._fn(self.signals)
            result = WorkerResult(ok=True, payload=payload, error=None)
            
        except Exception:
            err = traceback.format_exc()
            
            # 콘솔 출력
            try:
                print(err, file=sys.stderr, flush=True)
            except Exception:
                pass
            
            # error signal (안전한 emit)
            try:
                self.signals.error.emit(err)
            except RuntimeError as e:
                # Signal receiver deleted - 무시
                info_print(f"[Worker] Error signal receiver deleted: {e}", flush=True)
            except Exception as e:
                # 기타 예외
                info_print(f"[Worker] Error signal emit failed: {e}", flush=True)
            
            result = WorkerResult(ok=False, payload=None, error=err)
        
        # finished signal을 안전하게 emit
        if result:
            try:
                self.signals.finished.emit(result)
                info_print("[Worker] Signal emitted successfully", flush=True)
            except RuntimeError as e:
                # MainWindow 종료됨 - 무시
                info_print(f"[Worker] Window closed, skipping signal emission: {e}", flush=True)
            except Exception as e:
                # 기타 예외
                info_print(f"[Worker] Unexpected error during signal emission: {e}", flush=True)


class WorkerPool:
    def __init__(self) -> None:
        self._pool = QThreadPool.globalInstance()
        self._active_workers = [] 

    def start(self, worker: RunnableWorker) -> None:
        """Worker 시작 및 추적"""
        self._active_workers.append(worker)
        self._pool.start(worker)
        
        # 완료 시 리스트에서 제거
        def on_finished(result):
            try:
                self._active_workers.remove(worker)
            except ValueError:
                pass
        
        try:
            worker.signals.finished.connect(on_finished)
        except RuntimeError:
            pass

    def wait_all(self, timeout_ms: int = -1) -> bool:
        """모든 작업 완료 대기"""
        return self._pool.waitForDone(timeout_ms)

    def clear(self) -> None:
        """대기 중인 모든 작업 제거"""
        self._pool.clear()

    def active_thread_count(self) -> int:
        """현재 실행 중인 스레드 수"""
        return self._pool.activeThreadCount()
    
    def abort_all(self) -> None:
        """ 추가: 모든 Worker 중단 요청"""
        for worker in self._active_workers[:]:  # 복사본 순회
            try:
                worker.abort()
            except Exception:
                pass
    
    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """ 추가: Pool 완전 종료"""
        # 1. 대기 중인 작업 제거
        self.clear()
        
        # 2. 실행 중인 작업에 중단 요청
        self.abort_all()
        
        # 3. 완료 대기
        success = self.wait_all(timeout_ms)
        
        if not success:
            print(f"[WorkerPool] Warning: Some workers did not finish within {timeout_ms}ms", flush=True)
        
        return success
