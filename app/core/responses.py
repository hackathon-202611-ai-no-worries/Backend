from typing import Any
from fastapi.responses import JSONResponse

from app.core.casing import camelize


# 성공 응답의 data는 항상 camelCase로 변환하고 내부 필드(anon_id 등)를 제거한다 (API 명세 원칙).
# raw=True는 명세가 snake_case를 정한 예외(로그인 access_token)에만 쓴다.
def ok(data: Any, status_code: int = 200, raw: bool = False) -> JSONResponse:
    return JSONResponse(
        {"success": True, "data": data if raw else camelize(data)},
        status_code=status_code,
    )


def created(data: Any) -> JSONResponse:
    return ok(data, status_code=201)


def accepted(data: Any) -> JSONResponse:
    return ok(data, status_code=202)


def err(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        {"success": False, "error": {"code": code, "message": message}},
        status_code=status_code,
    )
