import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

# 테스트용 환경변수 설정 (실제 서비스 불필요)
os.environ.setdefault("FIREBASE_PROJECT_ID", "test-project")
os.environ.setdefault("FIREBASE_CREDENTIALS_PATH", "./firebase-credentials.json")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test")

from app.main import app


@pytest.fixture(autouse=True)
def _no_ai_retry_delay(monkeypatch):
    """AI 재시도 백오프(1s, 2s…) 없이 테스트를 돌린다."""
    from app.services.ai import _common
    monkeypatch.setattr(_common, "RETRY_BASE_DELAY_SEC", 0)


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
