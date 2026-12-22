"""Login, refresh rotativo e logout (SPEC §14, §17)."""

from datetime import timedelta
from functools import lru_cache

from fastapi import APIRouter, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.deps import client_ip
from app.core.errors import AppError, unauthorized
from app.core.ratelimit import RateLimiter
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    hash_refresh_token,
    lockout_until,
    needs_rehash,
    new_refresh_token,
    now_utc,
    verify_password,
)
from app.db.models import AppUser, RefreshToken
from app.db.session import system_session
from app.modules import audit
from app.modules.tenancy.schemas import DemoInfo, LoginRequest, RefreshRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@lru_cache
def login_limiter() -> RateLimiter:
    return RateLimiter(get_settings().login_rate_limit_per_minute)


def _issue(db: Session, user: AppUser) -> tuple[TokenResponse, RefreshToken]:
    access, expires_in = create_access_token(user.id)
    refresh, refresh_hash = new_refresh_token()
    row = RefreshToken(
        user_id=user.id,
        token_hash=refresh_hash,
        expires_at=now_utc() + timedelta(days=get_settings().refresh_token_days),
    )
    db.add(row)
    db.flush()
    return TokenResponse(access_token=access, refresh_token=refresh, expires_in=expires_in), row


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request) -> TokenResponse:
    ip = client_ip(request)
    login_limiter().check(f"ip:{ip}")
    settings = get_settings()
    invalid = AppError(401, "invalid_credentials", "e-mail ou senha inválidos")
    # O bloco decide o resultado sem lançar exceção, para que contador de falhas e auditoria
    # sejam gravados (commit) mesmo quando a resposta é de erro.
    error: AppError | None = None
    tokens: TokenResponse | None = None
    with system_session() as db:
        user = db.scalar(select(AppUser).where(AppUser.email == body.email.strip()))
        if user is None:
            verify_password(DUMMY_HASH, body.password)  # tempo de resposta constante
            audit.record(db, "auth.login_failed", metadata={"reason": "unknown_email"}, ip=ip)
            error = invalid
        elif user.locked_until and user.locked_until > now_utc():
            audit.record(db, "auth.login_blocked", actor_user_id=user.id, ip=ip)
            error = AppError(
                423,
                "account_locked",
                "conta bloqueada temporariamente por tentativas inválidas",
                {"locked_until": user.locked_until.isoformat()},
            )
        elif not verify_password(user.password_hash, body.password):
            user.failed_login_count += 1
            user.locked_until = lockout_until(user.failed_login_count, settings.lockout_threshold)
            audit.record(db, "auth.login_failed", actor_user_id=user.id, ip=ip)
            error = invalid
        else:
            user.failed_login_count = 0
            user.locked_until = None
            if needs_rehash(user.password_hash):
                user.password_hash = hash_password(body.password)
            tokens, _ = _issue(db, user)
            audit.record(db, "auth.login", actor_user_id=user.id, ip=ip)
    if error is not None:
        raise error
    assert tokens is not None  # noqa: S101 - garantido pelo fluxo acima
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, request: Request) -> TokenResponse:
    error: AppError | None = None
    tokens: TokenResponse | None = None
    with system_session() as db:
        row = db.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_refresh_token(body.refresh_token))
            .with_for_update()
        )
        user = db.get(AppUser, row.user_id) if row is not None else None
        if row is None or user is None or row.expires_at <= now_utc():
            error = unauthorized("refresh token inválido ou expirado")
        elif row.revoked_at is not None:
            # Reuso de token já rotacionado: possível roubo. Revoga todas as sessões do usuário.
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now_utc())
            )
            audit.record(db, "auth.refresh_reuse", actor_user_id=row.user_id, ip=client_ip(request))
            error = unauthorized("refresh token reutilizado; faça login novamente")
        else:
            tokens, new_row = _issue(db, user)
            row.revoked_at = now_utc()
            row.replaced_by_id = new_row.id
    if error is not None:
        raise error
    assert tokens is not None  # noqa: S101 - garantido pelo fluxo acima
    return tokens


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, request: Request) -> None:
    with system_session() as db:
        row = db.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(body.refresh_token)
            )
        )
        if row is not None and row.revoked_at is None:
            row.revoked_at = now_utc()
            audit.record(db, "auth.logout", actor_user_id=row.user_id, ip=client_ip(request))


@router.get("/demo", response_model=DemoInfo)
def demo_info() -> DemoInfo:
    """Credenciais públicas da demo (somente com DEMO_MODE=true)."""
    settings = get_settings()
    if not settings.demo_mode:
        return DemoInfo(enabled=False)
    return DemoInfo(
        enabled=True, email=settings.demo_email, password=settings.demo_password.get_secret_value()
    )
