from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    FIREBASE_PROJECT_ID: str
    FIREBASE_CREDENTIALS_PATH: str = "./firebase-credentials.json"
    # 배포 환경(Railway)용: 서비스 계정 키 JSON 전체를 문자열로. 설정되면 PATH보다 우선
    FIREBASE_CREDENTIALS_JSON: str | None = None

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    ANTHROPIC_API_KEY: str
    ANTHROPIC_MODEL: str = "claude-sonnet-4-6"

    APP_ENV: str = "development"
    BASE_URL: str = "http://localhost:8000"
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]

    # AI 배치: 질문 3개 또는 3초
    AI_BATCH_SIZE: int = 3
    AI_BATCH_TIMEOUT_SEC: float = 3.0
    AI_MAX_RETRIES: int = 3

    class Config:
        env_file = ".env"


settings = Settings()
