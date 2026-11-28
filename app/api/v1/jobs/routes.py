# Dev C 담당: 재설명 초안 생성 (FEAT-031)
import uuid
import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import AliasChoices, BaseModel, Field

from app.core.deps import get_professor
from app.core.firebase import get_db
from fastapi.responses import Response
from app.core.responses import accepted, ok, err
from app.core.openapi_docs import success, errors, responses as R
from app.services.ai.explanation_service import generate_explanation
from app.ws.event_bus import publish

router = APIRouter()

# create_task 결과를 보관하지 않으면 GC로 실행 도중 소멸될 수 있음
_background: set = set()


class ExplanationRequest(BaseModel):
    # 명세는 camelCase(targetLevel, maxLength). 기존 snake_case 요청도 허용
    style: str
    target_level: str = Field(validation_alias=AliasChoices("targetLevel", "target_level"))
    max_length: int = Field(default=600, validation_alias=AliasChoices("maxLength", "max_length"))


@router.post(
    "/clusters/{cluster_id}/explanation",
    status_code=202,
    summary="[교수] 재설명 초안 생성 요청 (비동기)",
    description="202와 `jobId`를 즉시 반환합니다. `GET /api/v1/jobs/{jobId}`를 폴링하거나 WebSocket `job.completed`(교수만) 이벤트로 결과를 받으세요.",
    responses=R(success({"job_id": "job-uuid", "type": "EXPLANATION_DRAFT"}, 202, "작업 접수됨"), errors(403, 404)),
)
async def create_explanation(
    cluster_id: str,
    body: ExplanationRequest,
    prof: dict = Depends(get_professor),
):
    db = get_db()
    cluster_doc = await db.collection("clusters").document(cluster_id).get()
    if not cluster_doc.exists:
        return err("NOT_FOUND", "클러스터를 찾을 수 없습니다.", 404)

    cluster = cluster_doc.to_dict()
    # 교수 소유 확인
    session_doc = await db.collection("sessions").document(cluster["session_id"]).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    job = {
        "id": job_id,
        "type": "EXPLANATION_DRAFT",
        "cluster_id": cluster_id,
        "session_id": cluster["session_id"],
        "professor_id": prof["sub"],
        "status": "PENDING",
        "result": None,
        "created_at": now.isoformat(),
    }
    await db.collection("jobs").document(job_id).set(job)

    task = asyncio.create_task(_run_explanation(job_id, cluster, body, db))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return accepted({"job_id": job_id, "type": "EXPLANATION_DRAFT"})


@router.get(
    "/jobs/{job_id}",
    summary="[교수] 작업 상태 조회",
    description="`status`: PENDING → PROCESSING → COMPLETED | FAILED. COMPLETED일 때 `result`에 결과가 담깁니다.",
    responses=R(success({
        "id": "job-uuid", "type": "EXPLANATION_DRAFT", "cluster_id": "cluster-uuid", "session_id": "session-uuid",
        "professor_id": "prof-uuid", "status": "COMPLETED", "result": {"headline": "...", "explanation": "..."},
        "created_at": "2026-11-29T10:12:00+00:00",
    }), errors(403, 404)),
)
async def get_job(job_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("jobs").document(job_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "작업을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    return ok(data)


@router.get(
    "/jobs/{job_id}/pdf",
    summary="[교수] 재설명 초안 PDF 다운로드",
    description="COMPLETED 상태인 재설명 초안을 PDF로 반환합니다.",
    response_class=Response,
)
async def get_job_pdf(job_id: str, prof: dict = Depends(get_professor)):
    from app.services.pdf_service import generate_explanation_pdf

    db = get_db()
    doc = await db.collection("jobs").document(job_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "작업을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    if data.get("status") != "COMPLETED" or not data.get("result"):
        return err("NOT_READY", "아직 생성 완료되지 않은 작업입니다.", 409)

    cluster_doc = await db.collection("clusters").document(data["cluster_id"]).get()
    cluster = cluster_doc.to_dict() if cluster_doc.exists else {}

    pdf_bytes = generate_explanation_pdf(cluster, data["result"])
    filename = f"explanation_{job_id[:8]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _run_explanation(job_id: str, cluster: dict, body: ExplanationRequest, db):
    from app.core.config import settings
    from app.services.ai._common import describe, logger, with_retry

    logger.info("재설명 초안 시작 job=%s cluster=%s", job_id, cluster.get("id"))
    await db.collection("jobs").document(job_id).update({"status": "PROCESSING"})

    try:
        result = await with_retry(
            lambda: generate_explanation(cluster, body.style, body.target_level, body.max_length),
            label=f"explanation job={job_id}",
            attempts=settings.AI_MAX_RETRIES,
        )
        await db.collection("jobs").document(job_id).update({
            "status": "COMPLETED",
            "result": result,
        })
        logger.info("재설명 초안 완료 job=%s", job_id)
    except Exception as e:
        logger.error("재설명 초안 생성 실패 job=%s: %s", job_id, describe(e))
        await db.collection("jobs").document(job_id).update({"status": "FAILED"})
        return

    # 명세: job.completed는 교수에게만, data는 camelCase
    from app.core.casing import camelize
    await publish(cluster["session_id"], {
        "event": "job.completed",
        "data": {"jobId": job_id, "type": "EXPLANATION_DRAFT", "result": camelize(result)},
        "ts": datetime.now(timezone.utc).isoformat(),
    }, professors_only=True)
