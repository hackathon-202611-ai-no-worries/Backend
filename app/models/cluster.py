from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime


class ClusterResponse(BaseModel):
    id: str
    session_id: str
    title: str
    summary: str
    question_count: int
    unique_student_count: int
    confusion_score: float
    rank: int
    status: str
    updated_at: datetime


class TopClusterItem(BaseModel):
    rank: int
    cluster_id: str
    title: str
    summary: str
    question_count: int
    unique_student_count: int
    confusion_score: float
    sample_questions: List[str]


class TopClustersResponse(BaseModel):
    updated_at: datetime
    items: List[TopClusterItem]
