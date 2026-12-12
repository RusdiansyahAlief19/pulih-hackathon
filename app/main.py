import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.seed import seed
from app.web import admin, admin_aktivasi, admin_pulih, admin_setup, publik, pusat_kendali, sms_masuk
from app.worker import jalan_terus

ROOT = Path(__file__).parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Untuk MVP tabel dibuat langsung; migrasi Alembic menyusul.
    Base.metadata.create_all(engine)
    s = get_settings()
    with SessionLocal() as db:
        seed(db, s)
    berhenti = threading.Event()
    if s.worker_embedded:
        threading.Thread(target=jalan_terus, args=(berhenti,), daemon=True).start()
    yield
    berhenti.set()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="PULIH", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(
        SessionMiddleware,
        secret_key=s.secret_key,
        https_only=s.session_https_only,
        same_site="lax",
        session_cookie="sigap_sesi",
    )
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    app.include_router(publik.router)
    app.include_router(admin.router)
    app.include_router(admin_aktivasi.router)
    app.include_router(admin_setup.router)
    app.include_router(admin_pulih.router)
    app.include_router(pusat_kendali.router)
    app.include_router(sms_masuk.router)
    return app


app = create_app()
