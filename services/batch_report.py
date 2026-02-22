# services/batch_report.py

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class ReportRow:
    status: str  # "OK" | "SKIP" | "ERR"
    src_path: str
    out_path: str
    message: str


class BatchReport:
    
    # ========================================
    # 초기화
    # ========================================    
    
    def __init__(self) -> None:
        self.rows: List[ReportRow] = []
    

    # ========================================
    # Public API 
    # ========================================
    
    def add_ok(self, src: str, out: str) -> None:
        self.rows.append(ReportRow(status="OK", src_path=src, out_path=out, message=""))
    
    def add_skip(self, src: str, reason: str) -> None:
        self.rows.append(ReportRow(status="SKIP", src_path=src, out_path="", message=reason))
    
    def add_err(self, src: str, msg: str) -> None:
        self.rows.append(ReportRow(status="ERR", src_path=src, out_path="", message=msg))
    
    def counts(self) -> tuple[int, int, int]:
        """카운트 반환 (ok, skip, err)"""
        ok = sum(1 for r in self.rows if r.status == "OK")
        skip = sum(1 for r in self.rows if r.status == "SKIP")
        err = sum(1 for r in self.rows if r.status == "ERR")
        return ok, skip, err
    

    # ========================================
    # 속성 추가
    # ========================================
    
    @property
    def ok_count(self) -> int:
        """성공 개수"""
        return sum(1 for r in self.rows if r.status == "OK")
    
    @property
    def skip_count(self) -> int:
        """건너뜀 개수"""
        return sum(1 for r in self.rows if r.status == "SKIP")
    
    @property
    def err_count(self) -> int:
        """오류 개수"""
        return sum(1 for r in self.rows if r.status == "ERR")
    
    @property
    def total_count(self) -> int:
        """전체 개수"""
        return len(self.rows)
    
    @property
    def success_rate(self) -> float:
        """성공률 (0-100)"""
        total = self.total_count
        if total == 0:
            return 0.0
        return (self.ok_count / total) * 100.0
    

    # ========================================
    # 필터링된 리스트 접근
    # ========================================
    
    @property
    def ok_list(self) -> List[ReportRow]:
        """성공 리스트"""
        return [r for r in self.rows if r.status == "OK"]
    
    @property
    def skip_list(self) -> List[ReportRow]:
        """건너뜀 리스트"""
        return [r for r in self.rows if r.status == "SKIP"]
    
    @property
    def err_list(self) -> List[ReportRow]:
        """오류 리스트"""
        return [r for r in self.rows if r.status == "ERR"]
    

    # ========================================
    # 유틸리티
    # ========================================
    
    def get_summary(self) -> str:
        """요약 문자열"""
        return (
            f"Batch Report:\n"
            f"  Success: {self.ok_count}\n"
            f"  Skipped: {self.skip_count}\n"
            f"  Errors: {self.err_count}\n"
            f"  Total: {self.total_count}\n"
            f"  Success Rate: {self.success_rate:.1f}%"
        )
    
    def __str__(self) -> str:
        return f"BatchReport(ok={self.ok_count}, skip={self.skip_count}, err={self.err_count})"
    
    def __repr__(self) -> str:
        return self.__str__()
