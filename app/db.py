from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    url = url or get_settings().database_url
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    return create_engine(url, **kwargs)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def siapkan_skema(eng=None) -> None:
    """Buat tabel yang belum ada, lalu tambahkan kolom baru ke database lama (mis. sigap.db) tanpa menghapus data."""
    from sqlalchemy import inspect, text

    import app.models  # noqa: F401  daftarkan semua tabel

    eng = eng or engine
    Base.metadata.create_all(eng)
    kolom = {c["name"] for c in inspect(eng).get_columns("pesan")}
    if "perubahan_id" not in kolom:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE pesan ADD COLUMN perubahan_id INTEGER"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
