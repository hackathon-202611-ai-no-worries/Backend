# Dev A 담당: 교수 로그인 (FEAT-002)
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.security import verify_password, create_access_token
from app.core.responses import ok, err
from app.core.openapi_docs import success, errors, responses as R
from app.core.firebase import get_db

router = APIRouter()


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post(
    "/login",
    summary="교수 로그인",
    description="이메일/비밀번호로 교수 JWT를 발급합니다. 이후 Authorize에 `access_token`을 입력하세요.",
    responses=R(success({"access_token": "eyJhbGciOi...", "token_type": "bearer"}, raw=True), errors(401, s401=("UNAUTHORIZED", "이메일 또는 비밀번호가 잘못되었습니다."))),
)
async def login(body: LoginRequest):
    db = get_db()
    # Firestore: professors/{email} 문서에서 조회
    doc = await db.collection("professors").document(body.email).get()
    if not doc.exists:
        return err("UNAUTHORIZED", "이메일 또는 비밀번호가 잘못되었습니다.", 401)

    data = doc.to_dict()
    if not verify_password(body.password, data["password_hash"]):
        return err("UNAUTHORIZED", "이메일 또는 비밀번호가 잘못되었습니다.", 401)

    token = create_access_token({
        "sub": data["id"],
        "email": body.email,
        "role": "PROFESSOR",
    })
    # 명세상 로그인 응답만 OAuth 관례대로 snake_case
    return ok({"access_token": token, "token_type": "bearer"}, raw=True)
