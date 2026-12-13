import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.db import SessionLocal, engine, siapkan_skema
from app.seed import seed
from app.web import admin, admin_aktivasi, admin_pulih, admin_setup, publik, pusat_kendali, sms_masuk
from app.worker import jalan_terus

ROOT = Path(__file__).parent

HEADER_KEAMANAN = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Untuk MVP tabel dibuat langsung; migrasi Alembic menyusul.
    siapkan_skema(engine)
    s = get_settings()
    with SessionLocal() as db:
        seed(db, s)
    berhenti = threading.Event()
    worker = None
    if s.worker_embedded:
        worker = threading.Thread(target=jalan_terus, args=(berhenti,), daemon=True)
        worker.start()
    try:
        yield
    finally:
        berhenti.set()
        if worker is not None:
            worker.join(timeout=5)
        engine.dispose()


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = FastAPI(title="PULIH", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(
        SessionMiddleware,
        secret_key=s.secret_key,
        https_only=s.session_https_only,
        same_site="lax",
        session_cookie="sigap_sesi",
    )

    @app.middleware("http")
    async def header_keamanan(request: Request, call_next):
        resp = await call_next(request)
        for k, v in HEADER_KEAMANAN.items():
            resp.headers.setdefault(k, v)
        if s.session_https_only:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp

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
