from pydantic import BaseModel
from typing import Optional, Any
from datetime import datetime
from enum import Enum


class JobStatus(str, Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class JobType(str, Enum):
    EXPLANATION_DRAFT = "EXPLANATION_DRAFT"


class ExplanationDraftRequest(BaseModel):
    style: str
    target_level: str
    max_length: int = 600


class ExplanationDraftContent(BaseModel):
    headline: str
    explanation: str
    example: str
    check_question: str


class JobResponse(BaseModel):
    id: str
    type: JobType
    status: JobStatus
    result: Optional[Any] = None
    created_at: datetime
