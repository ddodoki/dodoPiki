# services/batch_service.py

from __future__ import annotations

import os
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Dict, Sequence

from domain.config import JobConfig
from domain.debug import debug_print, error_print, info_print
from infra.image_utils import is_supported_image
from services.batch_report import BatchReport
from services.render_pipeline import save_rendered
from services.render_service import RenderAssets


# ========================================
# 1. 데이터 클래스 
# ========================================

@dataclass(frozen=True)
class BatchProgress:
    done: int
    total: int
    current_path: str
    last_output: str = ""
    status: str = ""  # "OK" | "SKIP" | "ERR"
    message: str = ""  # optional


# ========================================
# 2. 배치 서비스
# ========================================

class BatchService:
 
    def run(
        self,
        *,
        cfg: JobConfig,
        assets: RenderAssets,
        placements_provider: Callable[[str], Sequence],
        stop_requested: Callable[[], bool],
        emit_progress: Callable[[BatchProgress], None],
        max_workers: int = 4,
    ) -> BatchReport:
        """
        병렬 배치 처리
        max_workers: 동시 처리할 최대 작업 수
        """
        report = BatchReport()
        total = len(cfg.input_paths)
        done = 0
        
        if max_workers <= 0:
            max_workers = min(os.cpu_count() or 2, 8)
        
        info_print(f"Starting batch with {max_workers} workers", flush=True)

        _file_locks: Dict[str, threading.Lock] = {}

        def process_single_image(src: str) -> tuple[str, str, str, str]:
            """
            단일 이미지 처리
            Returns: (src, status, output_or_message, error_detail)
            """
            
            # 1. 파일 잠금으로 중복 실행 방지
            basename = os.path.basename(src)
            
            if src in _file_locks:
                if _file_locks[src].locked():
                    debug_print(f"[BATCH] Skipping {basename} (already processing)", flush=True)
                    return (src, "SKIP", "Already processing by another worker", "")
            
            # 새 잠금 생성
            _file_locks[src] = threading.Lock()
            
            try:
                with _file_locks[src]:
                    # 2. 중단 체크
                    if stop_requested():
                        debug_print(f"[BATCH] Skipping {basename} - cancelled", flush=True)
                        return (src, "STOP", "", "User cancelled")
                    
                    if not is_supported_image(src):
                        return (src, "SKIP", "Not supported image", "")
                    
                    try:
                        # 3. placements 생성 전 체크
                        placements = placements_provider(src)
                        
                        if stop_requested():
                            return (src, "STOP", "", "User cancelled")
                        
                        # 4. 렌더링
                        out_path = save_rendered(
                            src_path=src,
                            cfg=cfg,
                            assets=assets,
                            placements=placements,
                            stop_callback=stop_requested,
                        )
                        
                        if stop_requested():
                            debug_print(f"[BATCH] Completed but cancelled: {basename}", flush=True)
                            return (src, "STOP", out_path, "Completed but cancelled")
                        
                        return (src, "OK", out_path, "")
                    
                    except InterruptedError as ie:
                        info_print(f"[BATCH] Interrupted: {basename}", flush=True)
                        return (src, "STOP", "", str(ie))
                    
                    except Exception as exc:
                        error_detail = traceback.format_exc()
                        error_print(f"[BATCH] Error: {basename}: {exc}", flush=True)
                        return (src, "ERR", str(exc), error_detail)
            
            finally:
                # 5. 잠금 정리
                if src in _file_locks:
                    del _file_locks[src]

        # 병렬 처리 (개선된 중단 로직)
        executor = ThreadPoolExecutor(max_workers=max_workers)
        future_to_src = {}
        stop_now = False
        
        try:
            # 모든 작업 제출
            for src in cfg.input_paths:
                if stop_requested():
                    info_print("[BATCH] Stop requested before submission", flush=True)
                    break
                future = executor.submit(process_single_image, src)
                future_to_src[future] = src
            
            submitted_count = len(future_to_src)
            info_print(f"[BATCH] Submitted {submitted_count}/{total} tasks", flush=True)
            
            # 완료된 순서대로 처리 (중단 시에도 모든 결과 수집)
            for future in as_completed(future_to_src):
                # 중단 플래그 체크 (새 작업 제출만 중단)
                if stop_requested() and not stop_now:
                    info_print(f"[BATCH] Stop requested at {done}/{submitted_count}", flush=True)
                    stop_now = True
                    
                    # 미완료 작업 취소 시도 (아직 시작 안 한 작업만)
                    cancelled_count = 0
                    for f in future_to_src:
                        if not f.done():
                            if f.cancel():
                                cancelled_count += 1
                    
                    info_print(f"[BATCH] Cancelled {cancelled_count} pending tasks", flush=True)
                    # break 제거! 모든 완료된 결과를 받아야 함

                # 결과 처리 (중단 여부와 관계없이 완료된 모든 작업)
                try:
                    src, status, output_or_msg, error_detail = future.result()
                    done += 1
                    
                    self._process_result(
                        report, emit_progress, done, submitted_count,
                        src, status, output_or_msg, error_detail
                    )
                
                except Exception as e:
                    error_print(f"[BATCH] Future result error: {e}", flush=True)
                    done += 1
            
            # 취소된 작업만 SKIP으로 추가
            if stop_now or stop_requested():
                info_print("[BATCH] Processing cancelled tasks as SKIP", flush=True)
                for future, src in future_to_src.items():
                    if future.cancelled():  # 실제로 취소된 것만
                        report.add_skip(src, "Cancelled by user")
                        done += 1
                        emit_progress(BatchProgress(
                            done=done,
                            total=total,
                            current_path=src,
                            status="SKIP",
                            message="Cancelled"
                        ))
        
        except Exception as e:
            error_print(f"[BATCH] Unexpected error: {e}", flush=True)
            traceback.print_exc()
        
        finally:
            # Executor 정리 (Python 3.9+)
            try:
                executor.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                # Python 3.8 이하 (cancel_futures 미지원)
                executor.shutdown(wait=False)
            
            info_print(f"[BATCH] Complete. OK: {report.ok_count}, Skip: {report.skip_count}, Error: {report.err_count}", flush=True)
        
        return report


    def _process_result(
        self,
        report: BatchReport,
        emit_progress: Callable,
        done: int,
        total: int,
        src: str,
        status: str,
        output_or_msg: str,
        error_detail: str,
    ) -> None:
        """결과 처리 헬퍼"""
        
        if status == "STOP":
            report.add_skip(src, "Cancelled by user")
            emit_progress(BatchProgress(
                done=done,
                total=total,
                current_path=src,
                status="SKIP",
                message="Cancelled"
            ))
        
        elif status == "OK":
            report.add_ok(src, output_or_msg)
            emit_progress(BatchProgress(
                done=done,
                total=total,
                current_path=src,
                last_output=output_or_msg,
                status="OK"
            ))
        
        elif status == "SKIP":
            report.add_skip(src, output_or_msg)
            emit_progress(BatchProgress(
                done=done,
                total=total,
                current_path=src,
                status="SKIP",
                message=output_or_msg
            ))
        
        elif status == "ERR":
            report.add_err(src, output_or_msg)
            if error_detail:
                error_print(f"[BATCH] {src}: {error_detail}", flush=True)
            emit_progress(BatchProgress(
                done=done,
                total=total,
                current_path=src,
                status="ERR",
                message=output_or_msg
            ))
