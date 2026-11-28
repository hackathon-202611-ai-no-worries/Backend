from pydantic import BaseModel, Field, field_validator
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
    content: str = Field(..., min_length=1, max_length=500)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("질문 내용은 공백만으로 이루어질 수 없습니다.")
        return v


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
