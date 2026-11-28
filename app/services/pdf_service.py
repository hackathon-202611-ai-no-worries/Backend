# AI 생성 콘텐츠 PDF 추출 서비스
import io
import logging
import urllib.request
from pathlib import Path

from fpdf import FPDF

logger = logging.getLogger("app.pdf")

_FONT_DIR = Path(__file__).parent.parent.parent / "fonts"
_FONT_PATH = _FONT_DIR / "NanumGothic-Regular.ttf"
_FONT_BOLD_PATH = _FONT_DIR / "NanumGothic-Bold.ttf"
_FONT_URL = "https://github.com/google/fonts/raw/refs/heads/main/ofl/nanumgothic/NanumGothic-Regular.ttf"
_FONT_BOLD_URL = "https://github.com/google/fonts/raw/refs/heads/main/ofl/nanumgothic/NanumGothic-Bold.ttf"


def _ensure_font():
    _FONT_DIR.mkdir(exist_ok=True)
    for path, url in [(_FONT_PATH, _FONT_URL), (_FONT_BOLD_PATH, _FONT_BOLD_URL)]:
        if not path.exists():
            logger.info("한글 폰트 다운로드 중: %s", url)
            urllib.request.urlretrieve(url, path)
            logger.info("폰트 저장 완료: %s", path)


class _PDF(FPDF):
    def __init__(self):
        super().__init__(format="A4")
        self.set_margins(15, 15, 15)
        _ensure_font()
        self.add_font("Nanum", "", str(_FONT_PATH))
        self.add_font("Nanum", "B", str(_FONT_BOLD_PATH))
        self.set_auto_page_break(auto=True, margin=20)

    def header(self):
        self.set_font("Nanum", "", 9)
        self.set_text_color(150, 150, 150)
        self.cell(self.epw, 6, "MasterDoran - AI 생성 문서", align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(220, 220, 220)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-15)
        self.set_font("Nanum", "", 8)
        self.set_text_color(150, 150, 150)
        self.cell(self.epw, 8, f"{self.page_no()} / {{nb}}", align="C")

    def h1(self, text: str):
        self.set_font("Nanum", "B", 17)
        self.set_text_color(31, 73, 125)
        self.multi_cell(self.epw, 10, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def subtitle(self, text: str):
        self.set_font("Nanum", "", 10)
        self.set_text_color(100, 100, 100)
        self.multi_cell(self.epw, 6, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_draw_color(31, 73, 125)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(5)

    def section(self, label: str):
        self.set_font("Nanum", "B", 12)
        self.set_text_color(44, 116, 181)
        self.set_fill_color(237, 244, 255)
        self.cell(self.epw, 8, f"  {label}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def body(self, text: str):
        self.set_font("Nanum", "", 10)
        self.set_text_color(40, 40, 40)
        self.multi_cell(self.epw, 6.5, str(text) if text else "-", new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def kv(self, key: str, value: str):
        self.set_font("Nanum", "B", 10)
        self.set_text_color(80, 80, 80)
        self.cell(45, 7, key, new_x="RIGHT")
        self.set_font("Nanum", "", 10)
        self.set_text_color(30, 30, 30)
        self.multi_cell(self.epw - 45, 7, str(value) if value else "-", new_x="LMARGIN", new_y="NEXT")

    def divider(self):
        self.ln(2)
        self.set_draw_color(220, 220, 220)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def cluster_row(self, rank, title, score, q_count, summary):
        try:
            score = float(score or 0)
        except (TypeError, ValueError):
            score = 0.0
        self.set_font("Nanum", "B", 10)
        self.set_text_color(31, 73, 125)
        self.multi_cell(self.epw, 7, f"#{rank}  {title}  (혼란도 {score:.1f}점, 질문 {q_count}개)", new_x="LMARGIN", new_y="NEXT")
        if summary:
            self.set_font("Nanum", "", 9.5)
            self.set_text_color(80, 80, 80)
            self.multi_cell(self.epw, 6, f"    {summary}", new_x="LMARGIN", new_y="NEXT")
        self.divider()


def generate_report_pdf(session: dict, report: dict, clusters: list[dict]) -> bytes:
    """수업 리포트 PDF 생성."""
    pdf = _PDF()
    pdf.alias_nb_pages()
    pdf.add_page()

    title = session.get("title", "수업 회차")
    ended = (session.get("ended_at") or session.get("created_at") or "")[:10]
    pdf.h1(title)
    pdf.subtitle(f"수업 종료일: {ended}  |  수업 리포트")

    pdf.section("요약 통계")
    for k, v in [
        ("참여 학생", f"{session.get('participant_count', 0)}명"),
        ("전체 질문", f"{report.get('question_count', 0)}개"),
        ("답변 완료", f"{report.get('answered_count', 0)}개"),
        ("클러스터 수", f"{report.get('cluster_count', len(clusters))}개"),
    ]:
        pdf.kv(k, v)
    pdf.ln(4)

    if clusters:
        pdf.section("개념별 혼란도 순위")
        for c in sorted(clusters, key=lambda x: x.get("rank") or 999):
            pdf.cluster_row(
                c.get("rank", "?"),
                c.get("title", ""),
                c.get("confusion_score", 0),
                c.get("question_count", 0),
                c.get("summary", ""),
            )

    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()


def generate_explanation_pdf(cluster: dict, result: dict) -> bytes:
    """재설명 초안 PDF 생성."""
    pdf = _PDF()
    pdf.alias_nb_pages()
    pdf.add_page()

    pdf.h1(f"재설명 초안: {cluster.get('title', '')}")
    if cluster.get("summary"):
        pdf.subtitle(cluster["summary"])

    for label, key in [
        ("핵심 요약", "headline"),
        ("재설명 본문", "explanation"),
        ("구체적 예시", "example"),
        ("이해 확인 질문", "check_question"),
    ]:
        content = result.get(key) or result.get(
            "".join(w.capitalize() if i else w for i, w in enumerate(key.split("_"))), ""
        )
        if content:
            pdf.section(label)
            pdf.body(content)
            pdf.ln(2)

    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()
