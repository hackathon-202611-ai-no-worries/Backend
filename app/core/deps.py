from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.core.security import decode_token

bearer = HTTPBearer(
    scheme_name="JWT",
    description="교수 access_token 또는 학생 anon_token (Bearer 접두어 없이 입력)",
)


def get_professor(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
) -> dict:
    payload = decode_token(creds.credentials)
    if payload.get("role") != "PROFESSOR":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="FORBIDDEN")
    return payload


def get_student(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
) -> dict:
    payload = decode_token(creds.credentials)
    if payload.get("role") != "ANON":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="FORBIDDEN")
    return payload


def get_any_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
) -> dict:
    return decode_token(creds.credentials)
