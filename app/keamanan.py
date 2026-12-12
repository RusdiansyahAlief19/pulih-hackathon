"""Login admin (Argon2), token CSRF per sesi, dan pembatas percobaan login (aturan 7.1)."""

import secrets
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request

ph = PasswordHasher()
_percobaan: dict[str, deque] = defaultdict(deque)
BATAS_PERCOBAAN = 5
JENDELA_DETIK = 15 * 60


def hash_password(pw: str) -> str:
    return ph.hash(pw)


def cek_password(hash_: str, pw: str) -> bool:
    try:
        return ph.verify(hash_, pw)
    except VerifyMismatchError:
        return False


def boleh_mencoba(kunci: str) -> bool:
    now = time.monotonic()
    q = _percobaan[kunci]
    while q and now - q[0] > JENDELA_DETIK:
        q.popleft()
    return len(q) < BATAS_PERCOBAAN


def catat_gagal(kunci: str) -> None:
    _percobaan[kunci].append(time.monotonic())


def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(32)
        request.session["csrf"] = tok
    return tok


def cek_csrf(request: Request, token: str) -> None:
    if not token or not secrets.compare_digest(token, request.session.get("csrf", "")):
        raise HTTPException(status_code=400, detail="Token formulir tidak valid. Muat ulang halaman.")


def admin_wajib(request: Request) -> str:
    email = request.session.get("admin")
    if not email:
        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    return email
