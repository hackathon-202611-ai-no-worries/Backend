"""
PDF 생성 및 파일 저장 테스트
- generate_report_pdf: 수업 리포트 PDF 바이트 생성
- generate_explanation_pdf: 재설명 초안 PDF 바이트 생성
- 실제 파일로 저장되는지 확인 (output/ 디렉터리)
"""
import os
from pathlib import Path

import pytest

from app.services.pdf_service import generate_explanation_pdf, generate_report_pdf

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

SESSION = {
    "title": "3주차: 미분과 적분",
    "ended_at": "2026-11-01",
    "participant_count": 32,
}

REPORT = {
    "question_count": 38,
    "answered_count": 20,
    "cluster_count": 3,
}

CLUSTERS = [
    {
        "rank": 1,
        "title": "미분의 개념",
        "confusion_score": 8.7,
        "question_count": 15,
        "summary": "순간변화율과 도함수 정의를 혼동하는 질문이 많았음",
    },
    {
        "rank": 2,
        "title": "적분의 활용",
        "confusion_score": 6.2,
        "question_count": 10,
        "summary": "넓이 계산 시 부호 처리 방법에 대한 혼란",
    },
    {
        "rank": 3,
        "title": "극한과 연속성",
        "confusion_score": 4.5,
        "question_count": 7,
        "summary": "불연속점에서의 극한값 존재 여부",
    },
]

CLUSTER = {
    "title": "미분의 개념",
    "summary": "순간변화율과 도함수 정의에 대한 혼란",
}

EXPLANATION_RESULT = {
    "headline": "미분은 순간 변화율을 나타내는 도구입니다",
    "explanation": "함수 f(x)에서 x가 아주 조금 변할 때 f(x)가 얼마나 변하는지를 극한으로 나타낸 것이 미분입니다. f'(x) = lim(h→0) [f(x+h)-f(x)]/h",
    "example": "예를 들어 f(x) = x² 이면 f'(x) = 2x 입니다. x=3 일 때 순간 변화율은 6입니다.",
    "checkQuestion": "f(x) = x³ 의 미분값 f'(2) 는 얼마인가요?",
}


def test_generate_report_pdf_returns_bytes():
    """수업 리포트 PDF가 바이트를 반환하는지 확인."""
    result = generate_report_pdf(SESSION, REPORT, CLUSTERS)
    assert isinstance(result, bytes), "PDF 결과가 bytes 타입이어야 함"
    assert len(result) > 0, "PDF 바이트가 비어 있으면 안 됨"


def test_generate_report_pdf_is_valid_pdf():
    """수업 리포트 PDF가 유효한 PDF 파일인지 확인 (헤더 체크)."""
    result = generate_report_pdf(SESSION, REPORT, CLUSTERS)
    assert result[:4] == b"%PDF", "유효한 PDF 파일 헤더(%PDF)로 시작해야 함"


def test_generate_report_pdf_saves_to_file():
    """수업 리포트 PDF를 실제 파일로 저장."""
    result = generate_report_pdf(SESSION, REPORT, CLUSTERS)
    out_path = OUTPUT_DIR / "report_test.pdf"
    out_path.write_bytes(result)

    assert out_path.exists(), "PDF 파일이 생성되어야 함"
    assert out_path.stat().st_size > 0, "PDF 파일 크기가 0보다 커야 함"
    print(f"\n[저장 성공] {out_path}  ({out_path.stat().st_size:,} bytes)")


def test_generate_explanation_pdf_returns_bytes():
    """재설명 초안 PDF가 바이트를 반환하는지 확인."""
    result = generate_explanation_pdf(CLUSTER, EXPLANATION_RESULT)
    assert isinstance(result, bytes), "PDF 결과가 bytes 타입이어야 함"
    assert len(result) > 0, "PDF 바이트가 비어 있으면 안 됨"


def test_generate_explanation_pdf_is_valid_pdf():
    """재설명 초안 PDF가 유효한 PDF 파일인지 확인."""
    result = generate_explanation_pdf(CLUSTER, EXPLANATION_RESULT)
    assert result[:4] == b"%PDF", "유효한 PDF 파일 헤더(%PDF)로 시작해야 함"


def test_generate_explanation_pdf_saves_to_file():
    """재설명 초안 PDF를 실제 파일로 저장."""
    result = generate_explanation_pdf(CLUSTER, EXPLANATION_RESULT)
    out_path = OUTPUT_DIR / "explanation_test.pdf"
    out_path.write_bytes(result)

    assert out_path.exists(), "PDF 파일이 생성되어야 함"
    assert out_path.stat().st_size > 0, "PDF 파일 크기가 0보다 커야 함"
    print(f"\n[저장 성공] {out_path}  ({out_path.stat().st_size:,} bytes)")


def test_generate_explanation_pdf_camel_case_keys():
    """checkQuestion (camelCase) 키도 올바르게 처리되는지 확인."""
    result_camel = {
        "headline": "핵심 요약",
        "explanation": "설명 본문",
        "example": "예시",
        "checkQuestion": "확인 질문 (camelCase)",  # camelCase 키
    }
    result = generate_explanation_pdf(CLUSTER, result_camel)
    assert result[:4] == b"%PDF"
    out_path = OUTPUT_DIR / "explanation_camel_test.pdf"
    out_path.write_bytes(result)
    assert out_path.exists()


def test_generate_report_pdf_empty_clusters():
    """클러스터가 없을 때도 PDF가 정상 생성되는지 확인."""
    result = generate_report_pdf(SESSION, REPORT, [])
    assert result[:4] == b"%PDF"
    out_path = OUTPUT_DIR / "report_empty_clusters.pdf"
    out_path.write_bytes(result)
    assert out_path.exists()


def test_generate_explanation_pdf_missing_fields():
    """일부 필드 누락 시에도 PDF가 정상 생성되는지 확인."""
    partial_result = {
        "headline": "핵심 요약만 있음",
    }
    result = generate_explanation_pdf(CLUSTER, partial_result)
    assert result[:4] == b"%PDF"


def test_generate_report_pdf_none_score():
    """confusion_score가 None이어도 500 없이 생성되는지 확인."""
    clusters = [{"rank": 1, "title": "점수 없음", "confusion_score": None, "question_count": None}]
    result = generate_report_pdf(SESSION, REPORT, clusters)
    assert result[:4] == b"%PDF"


def test_kv_rows_start_at_left_margin():
    """kv 행 다음 커서가 왼쪽 여백으로 돌아와야 다음 행이 페이지 안에 그려짐."""
    from app.services.pdf_service import _PDF

    pdf = _PDF()
    pdf.add_page()
    pdf.kv("참여 학생", "32명")
    assert pdf.get_x() == pytest.approx(pdf.l_margin)
