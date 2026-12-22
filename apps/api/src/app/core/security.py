"""Senhas (Argon2id), tokens de acesso (JWT curto) e de refresh (opaco, rotativo) — SPEC §17."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings

_hasher = PasswordHasher()  # Argon2id com parâmetros recomendados
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


# Hash fixo para igualar o tempo de resposta quando o e-mail não existe.
DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def now_utc() -> datetime:
    return datetime.now(UTC)


def create_access_token(user_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    issued = now_utc()
    ttl = timedelta(minutes=settings.access_token_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "iat": issued,
        "exp": issued + ttl,
        "jti": secrets.token_hex(8),
    }
    token = jwt.encode(payload, settings.app_secret_key.get_secret_value(), algorithm=_ALGORITHM)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str) -> uuid.UUID | None:
    try:
        payload = jwt.decode(
            token,
            get_settings().app_secret_key.get_secret_value(),
            algorithms=[_ALGORITHM],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        return uuid.UUID(str(payload["sub"]))
    except ValueError:
        return None


def new_refresh_token() -> tuple[str, str]:
    """Retorna (token em claro para o cliente, hash armazenado no banco)."""
    token = secrets.token_urlsafe(48)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def lockout_until(failed_count: int, threshold: int) -> datetime | None:
    """Bloqueio progressivo: a partir do limite, 1, 2, 4... minutos (máx. 60)."""
    if failed_count < threshold:
        return None
    minutes = min(2 ** (failed_count - threshold), 60)
    return now_utc() + timedelta(minutes=minutes)
