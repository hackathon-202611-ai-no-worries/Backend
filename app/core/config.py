from pydantic import AliasChoices, Field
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

    # ANTHROPIC_* 또는 CLAUDE_* 이름 모두 허용 (해커톤 제공 프록시 키는 CLAUDE_* 로 배포됨)
    ANTHROPIC_API_KEY: str = Field(validation_alias=AliasChoices("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"))
    ANTHROPIC_MODEL: str = Field(
        default="claude-sonnet-4-6",
        validation_alias=AliasChoices("ANTHROPIC_MODEL", "CLAUDE_MODEL"),
    )
    # LiteLLM 등 프록시를 거칠 때의 API 주소. 비우면 Anthropic 공식 API 사용
    ANTHROPIC_BASE_URL: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_BASE_URL", "CLAUDE_BASE_URL"),
    )

    APP_ENV: str = "development"
    BASE_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]

    # AI 배치: 질문 3개 또는 3초
    AI_BATCH_SIZE: int = 3
    AI_BATCH_TIMEOUT_SEC: float = 3.0
    AI_MAX_RETRIES: int = 3

    class Config:
        env_file = ".env"
        # 같은 설정을 두 이름(ANTHROPIC_*/CLAUDE_*)으로 넣거나 .env에 안 쓰는 항목이 있어도 기동되도록
        extra = "ignore"


settings = Settings()
