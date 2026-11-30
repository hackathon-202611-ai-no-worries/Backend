from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.openapi_docs import API_DESCRIPTION, TAGS_METADATA
from app.core.responses import err
from app.api.v1.auth import router as auth_router
from app.api.v1.sessions import router as sessions_router
from app.api.v1.questions import router as questions_router
from app.api.v1.clusters import router as clusters_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.units import router as units_router
from app.api.v1.supplements import router as supplements_router
from app.api.v1.professors import router as professors_router
from app.ws.handler import router as ws_router

app = FastAPI(
    title="무엇이든 물어보시오 API",
    version="1.0.0",
    description=API_DESCRIPTION,
    openapi_tags=TAGS_METADATA,
    swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(sessions_router, prefix="/api/v1/sessions", tags=["sessions"])
# 명세 경로: /api/v1/sessions/{id}/questions...
app.include_router(questions_router, prefix="/api/v1", tags=["questions"])
# 구 경로(/api/v1/questions/sessions/...) 호환 — 문서에는 숨김. 프론트 전환 후 제거
app.include_router(questions_router, prefix="/api/v1/questions", tags=["questions"], include_in_schema=False)
app.include_router(clusters_router, prefix="/api/v1", tags=["clusters"])
app.include_router(jobs_router, prefix="/api/v1", tags=["jobs"])
app.include_router(units_router, prefix="/api/v1/units", tags=["units"])
app.include_router(supplements_router, prefix="/api/v1", tags=["supplements"])
app.include_router(professors_router, prefix="/api/v1/professors", tags=["professors"])
app.include_router(ws_router, tags=["websocket"])


# ── 에러 응답을 명세 형식({success:false, error:{code,message}})으로 통일 ──
_STATUS_CODES = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    429: "RATE_LIMITED",
}
_MESSAGES = {
    "UNAUTHORIZED": "인증이 필요하거나 토큰이 만료되었습니다.",
    "FORBIDDEN": "권한이 없습니다.",
    "NOT_FOUND": "리소스를 찾을 수 없습니다.",
}


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException):
    code = _STATUS_CODES.get(exc.status_code, "INTERNAL_ERROR" if exc.status_code >= 500 else "ERROR")
    detail = exc.detail if isinstance(exc.detail, str) else None
    # deps에서 detail에 에러 코드("FORBIDDEN" 등)를 넣어 던지는 경우 그대로 코드로 사용
    if detail and detail.isupper() and " " not in detail:
        code, detail = detail, None
    return err(code, detail or _MESSAGES.get(code, "요청을 처리할 수 없습니다."), exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(x) for x in first.get("loc", []) if x != "body")
    msg = first.get("msg", "요청 값이 올바르지 않습니다.")
    return err("VALIDATION_ERROR", f"{field}: {msg}" if field else msg, 422)


@app.get("/health", tags=["health"], summary="헬스 체크")
def health():
    return {"success": True, "data": {"status": "ok"}}
