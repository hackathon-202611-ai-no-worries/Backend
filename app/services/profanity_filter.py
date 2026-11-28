# 욕설·비난 단어 키워드 사전 필터 — AI 없이 즉시 차단
# AI 판단이 느린 명확한 욕설은 여기서 걸러, 배치 대기(최대 3초) + AI 호출(2-5초)을 건너뜀.
# 불명확한 경계선 케이스(간접적 비하 등)는 AI가 최종 판단.
import re

_PATTERNS: list[str] = [
    # ── 한국어 욕설 ──────────────────────────────────────────────────────────
    r"씨\s*발", r"시\s*발", r"ㅅ\s*ㅂ",
    r"개\s*새\s*끼", r"개\s*새", r"ㄱ\s*ㅅ\s*ㄲ",
    r"미\s*친\s*놈", r"미\s*친\s*년", r"미\s*친\s*새", r"ㅁ\s*ㅊ",
    r"병\s*신", r"ㅂ\s*ㅅ",
    r"존\s*나", r"ㅈ\s*나",
    r"좆", r"ㅈ\s*같",
    r"보\s*지", r"자\s*지",
    r"개\s*년", r"개\s*놈",
    r"썅", r"쌍\s*년", r"쌍\s*놈",
    r"지\s*랄", r"ㅈ\s*ㄹ",
    r"염\s*병",
    r"십\s*새", r"십\s*팔",
    r"꺼\s*져", r"죽\s*어\s*버", r"뒤\s*져",
    r"창\s*녀", r"창\s*놈",
    r"찐\s*따", r"찐따",
    r"돼\s*지\s*같",
    # ── 영어 욕설 ───────────────────────────────────────────────────────────
    r"\bf+u+c+k+\b", r"\bsh+i+t+\b", r"\ba+s+s+h+o+l+e+\b",
    r"\bb+i+t+c+h+\b", r"\bc+u+n+t+\b", r"\bd+i+c+k+\b",
    r"\bbs+tard\b", r"\bfag\b", r"\bwtf\b",
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]


def is_profanity(text: str) -> bool:
    """욕설·비난 단어가 포함되어 있으면 True."""
    for pattern in _COMPILED:
        if pattern.search(text):
            return True
    return False
