from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    FIREBASE_PROJECT_ID: str
    FIREBASE_CREDENTIALS_PATH: str = "./firebase-credentials.json"

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    ANTHROPIC_API_KEY: str
    ANTHROPIC_MODEL: str = "claude-sonnet-4-6"

    APP_ENV: str = "development"
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]

    # AI 배치: 질문 3개 또는 3초
    AI_BATCH_SIZE: int = 3
    AI_BATCH_TIMEOUT_SEC: float = 3.0
    AI_MAX_RETRIES: int = 3

    class Config:
        env_file = ".env"


settings = Settings()
