import uuid
import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Optional

from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok, created, accepted, err

router = APIRouter()


class UnitCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None


@router.post("")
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


@router.get("")
async def list_units(prof: dict = Depends(get_professor)):
    db = get_db()
    query = db.collection("units").where("professor_id", "==", prof["sub"]).order_by("created_at", direction="DESCENDING")
    units = [d.to_dict() async for d in query.stream()]
    return ok(units)


@router.get("/{unit_id}")
async def get_unit(unit_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("units").document(unit_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "단원을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    return ok(data)


@router.post("/{unit_id}/supplement")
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
    from app.ws.event_bus import publish

    await db.collection("jobs").document(job_id).update({"status": "PROCESSING"})

    for attempt in range(settings.AI_MAX_RETRIES):
        try:
            result = await generate_supplement(unit_data["title"], unit_data.get("description"))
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
            await publish(unit_id, {
                "event": "job.completed",
                "data": {"job_id": job_id, "unit_id": unit_id},
                "ts": now.isoformat(),
            })
            return
        except Exception:
            if attempt == settings.AI_MAX_RETRIES - 1:
                await db.collection("jobs").document(job_id).update({"status": "FAILED"})


@router.delete("/{unit_id}")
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
