from pydantic import AliasChoices, BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class SessionStatus(str, Enum):
    READY = "READY"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"


class SessionCreate(BaseModel):
    # 명세는 camelCase(unitIds, scheduledAt). 기존 snake_case 요청도 허용
    title: str
    unit_ids: List[str] = Field(default=[], validation_alias=AliasChoices("unitIds", "unit_ids"))
    scheduled_at: datetime = Field(validation_alias=AliasChoices("scheduledAt", "scheduled_at"))


class SessionResponse(BaseModel):
    id: str
    title: str
    unit_ids: List[str]
    scheduled_at: datetime
    status: SessionStatus
    join_code: str
    join_url: str
    created_at: datetime
