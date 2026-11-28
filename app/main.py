from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.openapi_docs import API_DESCRIPTION, TAGS_METADATA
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
    title="헷갈림 지도 API",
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
app.include_router(questions_router, prefix="/api/v1/questions", tags=["questions"])
app.include_router(clusters_router, prefix="/api/v1", tags=["clusters"])
app.include_router(jobs_router, prefix="/api/v1", tags=["jobs"])
app.include_router(units_router, prefix="/api/v1/units", tags=["units"])
app.include_router(supplements_router, prefix="/api/v1", tags=["supplements"])
app.include_router(professors_router, prefix="/api/v1/professors", tags=["professors"])
app.include_router(ws_router, tags=["websocket"])


@app.get("/health", tags=["health"], summary="헬스 체크")
def health():
    return {"success": True, "data": {"status": "ok"}}
