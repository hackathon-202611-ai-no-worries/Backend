from fastapi import APIRouter, Depends
from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok
from app.core.openapi_docs import success, responses as R

router = APIRouter()


@router.get(
    "/me/concept-scores",
    summary="[교수] 개념(단원)별 이해도 점수",
    description="점수 오름차순(취약한 개념 먼저).",
    responses=R(success([{"professor_id": "prof-uuid", "unit_id": "unit-uuid-1", "score": 42}])),
)
async def get_concept_scores(prof: dict = Depends(get_professor)):
    db = get_db()
    scores = []
    async for doc in db.collection("concept_scores").where("professor_id", "==", prof["sub"]).stream():
        scores.append(doc.to_dict())
    scores.sort(key=lambda s: s.get("score", 0))
    return ok(scores)
