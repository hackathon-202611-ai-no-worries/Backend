from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.core.security import decode_token

bearer = HTTPBearer(
    # 헤더 누락 시 FastAPI 기본값(403 Not authenticated) 대신 401 UNAUTHORIZED로 응답
    auto_error=False,
    scheme_name="JWT",
    description="교수 access_token 또는 학생 anon_token (Bearer 접두어 없이 입력)",
)


def _decode(creds: HTTPAuthorizationCredentials | None) -> dict:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="UNAUTHORIZED")
    return decode_token(creds.credentials)


def get_professor(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    payload = _decode(creds)
    if payload.get("role") != "PROFESSOR":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="FORBIDDEN")
    return payload


def get_student(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    payload = _decode(creds)
    if payload.get("role") != "ANON":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="FORBIDDEN")
    return payload


def get_any_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    return _decode(creds)
