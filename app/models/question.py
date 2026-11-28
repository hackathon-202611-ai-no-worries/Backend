from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from enum import Enum


class QuestionStatus(str, Enum):
    OPEN = "OPEN"
    ANSWERED = "ANSWERED"
    HIDDEN = "HIDDEN"


class AiStatus(str, Enum):
    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class QuestionCreate(BaseModel):
    content: str


class QuestionResponse(BaseModel):
    id: str
    content: str
    cluster_id: Optional[str]
    ai_status: AiStatus
    status: QuestionStatus
    upvote_count: int
    created_at: datetime


class QuestionStatusUpdate(BaseModel):
    status: QuestionStatus
