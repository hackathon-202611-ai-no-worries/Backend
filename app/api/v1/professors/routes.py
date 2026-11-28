from fastapi import APIRouter, Depends
from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok

router = APIRouter()


@router.get("/me/concept-scores")
async def get_concept_scores(prof: dict = Depends(get_professor)):
    db = get_db()
    scores = []
    async for doc in db.collection("concept_scores").where("professor_id", "==", prof["sub"]).stream():
        scores.append(doc.to_dict())
    scores.sort(key=lambda s: s.get("score", 0))
    return ok(scores)
