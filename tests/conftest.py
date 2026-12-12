import os

os.environ.update(
    {
        "DATABASE_URL": "sqlite:///./test_sigap.db",
        "MAGMA_MODE": "contoh",
        "SECRET_KEY": "tes",
        "ADMIN_EMAIL": "admin@contoh.id",
        "ADMIN_PASSWORD": "rahasia-tes-123",
        "SMS_WEBHOOK_TOKEN": "token-tes",
        "WORKER_EMBEDDED": "false",
        "LOKASI_PUBLIK_LIVE": "false",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    if os.path.exists("test_sigap.db"):
        os.remove("test_sigap.db")
    from app.main import app

    with TestClient(app) as c:
        yield c
    os.remove("test_sigap.db")


@pytest.fixture
def db():
    from app.db import SessionLocal

    with SessionLocal() as s:
        yield s
