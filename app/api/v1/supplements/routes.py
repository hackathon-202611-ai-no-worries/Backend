# Dev B 담당: 보충자료 배포 (F-10)
#
# 경로 설계 근거:
#   요구사항 초안: POST /api/v1/supplements/{supplementId}/distribute
#   실제 구현:    POST /api/v1/sessions/{sessionId}/supplements/{supplementId}/distribute
#   이유: WS 이벤트 발행 대상 결정에 session_id 필수.
#         supplements 문서에 session_id 필드 없음(DB_STRUCTURE.md).
#         F-09 완료 후 supplements에 session_id 추가 또는 body로 받는 방식으로 팀 협의 필요.
#
# F-09 연동 의존성:
#   Dev C(F-09)가 supplements/{supplement_id} 문서를 생성해야 배포 가능.
#   supplements 문서 필드명(explanation, examples, check_question, unit_id, professor_id)은
#   DB_STRUCTURE.md 기준이며, F-09 실제 구현과 일치 여부 확인 필요.
#
# WS 이벤트 content 필드 구조:
#   현재 이벤트명 'supplement.distributed' 및 data 구조는 Dev C, 프론트엔드와 합의 필요.
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from google.cloud.firestore_v1.async_transaction import async_transactional

from app.core.deps import get_professor
from app.core.firebase import get_db
from app.core.responses import ok, err
from app.core.openapi_docs import success, errors, SUPPLEMENT_EXAMPLE, responses as R
from app.ws.event_bus import publish

router = APIRouter()


class _AlreadyDistributed(Exception):
    """트랜잭션 내 중복 배포 감지용 내부 예외"""


async def _run_distribute_transaction(db, supp_ref, now: datetime) -> None:
    """
    Firestore 비동기 트랜잭션으로 distributed 조회·업데이트를 원자적으로 처리.
    동시 요청이 들어와도 하나만 성공하고 나머지는 _AlreadyDistributed를 발생시킨다.

    테스트에서는 이 함수 자체를 mock으로 대체한다.
    실제 Firestore에서는 async_transactional이 트랜잭션 재시도를 처리한다.
    WS 이벤트는 이 함수 성공 이후에만 발행되므로 재시도 중 중복 발행 없음.
    """
    @async_transactional
    async def _txn(tx):
        snap = await supp_ref.get(transaction=tx)
        if not snap.exists or snap.to_dict().get("distributed") is True:
            raise _AlreadyDistributed()
        tx.update(supp_ref, {
            "distributed": True,
            "distributed_at": now.isoformat(),
        })

    transaction = db.transaction()
    await _txn(transaction)


@router.post(
    "/sessions/{session_id}/supplements/{supplement_id}/distribute",
    summary="[교수] 보충자료 학생 배포",
    description="1회만 가능. 성공 시 회차 전체에 `supplement.distributed` 이벤트가 발행됩니다.",
    responses=R(success({"supplementId": "supp-uuid", "distributed": True, "distributedAt": "2026-11-29T10:40:00+00:00"}), errors(403, 404, 409, 500, s409=("CONFLICT", "이미 배포된 보충자료입니다."))),
)
async def distribute_supplement(
    session_id: str,
    supplement_id: str,
    prof: dict = Depends(get_professor),
):
    db = get_db()

    # 교수가 해당 세션 소유자인지 확인
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    # 보충자료 존재 여부 및 소유권 선행 확인 (트랜잭션 외부 — 빠른 실패)
    supp_ref = db.collection("supplements").document(supplement_id)
    supp_doc = await supp_ref.get()
    if not supp_doc.exists:
        return err("NOT_FOUND", "보충자료를 찾을 수 없습니다.", 404)

    supp_data = supp_doc.to_dict()

    # 보충자료 소유권 확인 (생성한 교수만 배포 가능)
    if supp_data.get("professor_id") != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    # 낙관적 중복 체크 (트랜잭션 진입 전 빠른 경로)
    if supp_data.get("distributed") is True:
        return err("CONFLICT", "이미 배포된 보충자료입니다.", 409)

    now = datetime.now(timezone.utc)

    # 비동기 트랜잭션: distributed 조회 + 업데이트 원자적 처리
    # 동시 요청이 낙관적 체크를 통과하더라도 트랜잭션이 최종 보호
    # WS 이벤트는 트랜잭션 커밋 성공 이후에만 발행 (재시도 중 중복 발행 없음)
    try:
        await _run_distribute_transaction(db, supp_ref, now)
    except _AlreadyDistributed:
        return err("CONFLICT", "이미 배포된 보충자료입니다.", 409)
    except Exception:
        return err("INTERNAL_ERROR", "배포 처리에 실패했습니다.", 500)

    # WS 이벤트: supplement.distributed (해당 회차 전체 발송, only_to 미지정)
    # 이벤트명·data 구조는 Dev C·프론트엔드와 합의 필요 (F-09 연동 시 재확인)
    ws_data = {
        "supplementId": supplement_id,
        "unitId": supp_data.get("unit_id"),
        "explanation": supp_data.get("explanation"),
        "examples": supp_data.get("examples", []),
        "checkQuestion": supp_data.get("check_question"),
    }
    await publish(session_id, {
        "event": "supplement.distributed",
        "data": ws_data,
        "ts": now.isoformat(),
    })

    return ok({
        "supplementId": supplement_id,
        "distributed": True,
        "distributedAt": now.isoformat(),
    })


@router.get(
    "/sessions/{session_id}/supplements/{supplement_id}",
    summary="[교수] 보충자료 조회",
    responses=R(success(SUPPLEMENT_EXAMPLE), errors(403, 404)),
)
async def get_supplement(
    session_id: str,
    supplement_id: str,
    prof: dict = Depends(get_professor),
):
    """배포된 보충자료 단건 조회 — 프론트엔드 확인용"""
    db = get_db()

    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    supp_doc = await db.collection("supplements").document(supplement_id).get()
    if not supp_doc.exists:
        return err("NOT_FOUND", "보충자료를 찾을 수 없습니다.", 404)

    data = supp_doc.to_dict()
    if data.get("professor_id") != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    return ok(_to_response(data))


def _to_response(s: dict) -> dict:
    """Firestore snake_case → camelCase API 응답"""
    return {
        "id": s["id"],
        "unitId": s.get("unit_id"),
        "explanation": s.get("explanation"),
        "examples": s.get("examples", []),
        "checkQuestion": s.get("check_question"),
        "distributed": s.get("distributed", False),
        "distributedAt": s.get("distributed_at"),
        "createdAt": s.get("created_at"),
    }
