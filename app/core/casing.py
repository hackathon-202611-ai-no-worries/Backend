"""Firestore(snake_case) 문서 → API 응답(camelCase) 변환.

API 명세 원칙: 응답 필드명은 camelCase. DB는 snake_case를 유지한다.
익명성 규칙에 따라 anon_id 등 내부 필드는 응답에서 항상 제거한다.
"""
from typing import Any

# 어떤 응답에도 나가면 안 되는 내부 필드
PRIVATE_FIELDS = frozenset({"anon_id", "password_hash", "is_mock"})


def to_camel(key: str) -> str:
    head, *rest = key.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def camelize(obj: Any, drop: frozenset[str] = PRIVATE_FIELDS) -> Any:
    """dict/list를 재귀적으로 camelCase로 변환하고 내부 필드를 제거한다."""
    if isinstance(obj, dict):
        return {to_camel(k): camelize(v, drop) for k, v in obj.items() if k not in drop}
    if isinstance(obj, list):
        return [camelize(v, drop) for v in obj]
    return obj
