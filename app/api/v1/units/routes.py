import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Optional

from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok, created, err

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
