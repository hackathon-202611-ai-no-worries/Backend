# Dev C 담당: 재설명 초안 생성 (FEAT-031)
# 동기 방식 — AI 호출 후 결과를 즉시 반환. 비동기 job 추적 불필요.
import uuid
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import AliasChoices, BaseModel, Field

from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok, err
from app.core.openapi_docs import success, errors, responses as R
from app.services.ai.explanation_service import generate_explanation
from app.services.pdf_service import generate_explanation_pdf

router = APIRouter()
logger = logging.getLogger("app.jobs")


class ExplanationRequest(BaseModel):
    style: str = "쉽고 친근하게"
    target_level: str = Field(default="학부 1학년", validation_alias=AliasChoices("targetLevel", "target_level"))
    max_length: int = Field(default=800, validation_alias=AliasChoices("maxLength", "max_length"))


@router.post(
    "/clusters/{cluster_id}/explanation",
    summary="[교수] 재설명 초안 생성 (동기)",
    description="AI가 클러스터 질문들을 분석해 재설명 초안을 생성하고 결과를 즉시 반환합니다. 완료까지 3~8초 소요됩니다.",
    responses=R(success({
        "jobId": "job-uuid",
        "clusterId": "cluster-uuid",
        "result": {
            "headline": "핵심 한 줄 요약",
            "explanation": "재설명 본문",
            "example": "구체적 예시",
            "checkQuestion": "이해 확인 질문",
        },
        "pdfUrl": "/api/v1/jobs/job-uuid/pdf",
    }), errors(403, 404, 500)),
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
    session_doc = await db.collection("sessions").document(cluster["session_id"]).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    # 클러스터에 속한 질문 내용 조회 → AI 프롬프트에 포함
    questions = []
    async for doc in (
        db.collection("questions")
        .where("cluster_id", "==", cluster_id)
        .where("status", "in", ["OPEN", "ANSWERED"])
        .stream()
    ):
        q = doc.to_dict()
        questions.append(q.get("content", ""))

    logger.info("재설명 초안 생성 시작 cluster=%s 질문수=%d", cluster_id, len(questions))

    try:
        result = await generate_explanation(
            cluster, body.style, body.target_level, body.max_length, questions
        )
    except Exception as e:
        logger.error("재설명 초안 생성 실패 cluster=%s: %s", cluster_id, e)
        return err("AI_ERROR", "AI 생성 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요.", 500)

    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    await db.collection("jobs").document(job_id).set({
        "id": job_id,
        "type": "EXPLANATION_DRAFT",
        "cluster_id": cluster_id,
        "session_id": cluster["session_id"],
        "professor_id": prof["sub"],
        "status": "COMPLETED",
        "result": result,
        "created_at": now.isoformat(),
    })

    logger.info("재설명 초안 완료 job=%s", job_id)
    return ok({
        "jobId": job_id,
        "clusterId": cluster_id,
        "result": result,
        "pdfUrl": f"/api/v1/jobs/{job_id}/pdf",
    })


@router.get(
    "/jobs/{job_id}",
    summary="[교수] 작업 결과 조회",
    responses=R(success({"id": "job-uuid", "status": "COMPLETED", "result": {}}), errors(403, 404)),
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
    response_class=Response,
)
async def get_job_pdf(job_id: str, prof: dict = Depends(get_professor)):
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
