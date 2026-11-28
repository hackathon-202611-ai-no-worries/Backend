import uuid
import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Optional

from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok, created, accepted, err
from app.core.openapi_docs import success, errors, UNIT_EXAMPLE, responses as R

router = APIRouter()


class UnitCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None


@router.post(
    "",
    status_code=201,
    summary="[교수] 단원 생성",
    responses=R(success(UNIT_EXAMPLE, 201, "생성됨")),
)
async def create_unit(body: UnitCreate, prof: dict = Depends(get_professor)):
    db = get_db()
    unit_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    doc = {
        "id": unit_id,
        "professor_id": prof["sub"],
        "title": body.title,
        "description": body.description,
        "created_at": now.isoformat(),
    }
    await db.collection("units").document(unit_id).set(doc)
    return created(doc)


@router.get(
    "",
    summary="[교수] 내 단원 목록",
    responses=R(success([UNIT_EXAMPLE])),
)
async def list_units(prof: dict = Depends(get_professor)):
    db = get_db()
    # order_by를 쓰면 Firestore 복합 색인이 필요하므로 정렬은 메모리에서 한다
    query = db.collection("units").where("professor_id", "==", prof["sub"])
    units = [d.to_dict() async for d in query.stream()]
    units.sort(key=lambda u: u.get("created_at", ""), reverse=True)
    return ok(units)


@router.get(
    "/{unit_id}",
    summary="[교수] 단원 상세",
    responses=R(success(UNIT_EXAMPLE), errors(403, 404)),
)
async def get_unit(unit_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("units").document(unit_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "단원을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    return ok(data)


@router.post(
    "/{unit_id}/supplement",
    status_code=202,
    summary="[교수] 보충자료 AI 생성 요청 (비동기)",
    description="202와 `jobId`를 반환합니다. 완료되면 `jobId`와 같은 ID로 보충자료가 생성됩니다 (`GET /api/v1/jobs/{jobId}`를 폴링, WebSocket 알림 없음).",
    responses=R(success({"job_id": "job-uuid", "type": "SUPPLEMENT"}, 202, "작업 접수됨"), errors(403, 404)),
)
async def create_supplement(unit_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("units").document(unit_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "단원을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    job = {
        "id": job_id,
        "type": "SUPPLEMENT",
        "unit_id": unit_id,
        "professor_id": prof["sub"],
        "status": "PENDING",
        "result": None,
        "created_at": now.isoformat(),
    }
    await db.collection("jobs").document(job_id).set(job)
    asyncio.create_task(_run_supplement(job_id, unit_id, data, db))
    return accepted({"job_id": job_id, "type": "SUPPLEMENT"})


async def _run_supplement(job_id: str, unit_id: str, unit_data: dict, db):
    from app.core.config import settings
    from app.services.ai.supplement_service import generate_supplement

    from app.services.ai._common import describe, logger, with_retry

    await db.collection("jobs").document(job_id).update({"status": "PROCESSING"})

    # AI 호출만 재시도하고, 저장은 성공한 결과로 한 번만 한다
    try:
        result = await with_retry(
            lambda: generate_supplement(unit_data["title"], unit_data.get("description")),
            label=f"supplement job={job_id}",
            attempts=settings.AI_MAX_RETRIES,
        )
        now = datetime.now(timezone.utc)
        supplement = {
            "id": job_id,
            "unit_id": unit_id,
            "professor_id": unit_data["professor_id"],
            "explanation": result.get("explanation", ""),
            "examples": result.get("examples", []),
            "check_question": result.get("check_question", ""),
            "distributed": False,
            "distributed_at": None,
            "created_at": now.isoformat(),
        }
        await db.collection("supplements").document(job_id).set(supplement)
        await db.collection("jobs").document(job_id).update({
            "status": "COMPLETED",
            "result": result,
        })
    except Exception as e:
        logger.error("보충자료 생성 실패 job=%s: %s", job_id, describe(e))
        await db.collection("jobs").document(job_id).update({"status": "FAILED"})
        return

    # 보충자료 생성은 특정 회차에 속하지 않아 WebSocket으로 알릴 대상이 없다
    # (기존 코드는 unit_id를 회차 id 자리에 넣어 아무도 받지 못했음).
    # 프론트는 GET /jobs/{jobId}를 폴링해 COMPLETED를 확인한다.


@router.delete(
    "/{unit_id}",
    summary="[교수] 단원 삭제",
    responses=R(success({"deleted": "unit-uuid-1"}), errors(403, 404)),
)
async def delete_unit(unit_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("units").document(unit_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "단원을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    await db.collection("units").document(unit_id).delete()
    return ok({"deleted": unit_id})
