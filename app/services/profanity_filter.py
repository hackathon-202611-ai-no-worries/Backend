# 욕설·비난·스팸 사전 필터 — AI 없이 즉시 차단
# 명확한 패턴만 잡아 오탐을 최소화. 의미 판단이 필요한 경계선 케이스는 AI가 최종 처리.
import re
import unicodedata

_PROFANITY: list[str] = [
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

_COMPILED = [re.compile(p, re.IGNORECASE) for p in _PROFANITY]

# 한글 자모 단독 사용 (받침 없는 초성/중성만 나열) — 도배·키보드 난타 감지용
_JAMO_ONLY = re.compile(r"^[ㄱ-ㆎ\s!?.,~\-]+$")
# 같은 문자가 5번 이상 연속 (ㅋㅋㅋㅋㅋ, 아아아아아, !!!!! 등)
_REPEAT = re.compile(r"(.)\1{4,}")
# 공백 제외 전체가 ASCII 기호·숫자로만 구성 (기호 난타)
_SYMBOL_ONLY = re.compile(r"^[!-/:-@\[-`{-~\d\s]+$")


def _is_gibberish(text: str) -> bool:
    """키보드 난타·자모 도배·반복 문자 등 명백한 무의미 입력."""
    stripped = text.strip()
    if not stripped:
        return True
    if _JAMO_ONLY.match(stripped):
        return True
    if _REPEAT.search(stripped):
        return True
    if len(stripped) >= 3 and _SYMBOL_ONLY.match(stripped):
        return True
    return False


def is_blocked(text: str) -> bool:
    """욕설·비난·무의미 도배면 True. AI 없이 즉시 판단."""
    for pattern in _COMPILED:
        if pattern.search(text):
            return True
    return _is_gibberish(text)
