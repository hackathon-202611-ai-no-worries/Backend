from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class SessionStatus(str, Enum):
    READY = "READY"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"


class SessionCreate(BaseModel):
    title: str
    unit_ids: List[str] = []
    scheduled_at: datetime


class SessionResponse(BaseModel):
    id: str
    title: str
    unit_ids: List[str]
    scheduled_at: datetime
    status: SessionStatus
    join_code: str
    join_url: str
    created_at: datetime
