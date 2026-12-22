"""Ponto de entrada da API (monolito modular, ADR-001)."""

import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

import tax_engine
from app.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine
from app.modules.tenancy import auth as auth_routes
from app.modules.tenancy import router as tenancy_routes

API_VERSION = "0.1.0"
log = get_logger("http")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}
# A documentação interativa (/docs) carrega JS/CSS de CDN; usa uma CSP própria.
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com"
)

health_router = APIRouter(tags=["infra"])


@health_router.get("/health")
def health() -> dict[str, str]:
    status = "ok"
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
        status = "degraded"
    return {
        "status": status,
        "database": database,
        "api_version": API_VERSION,
        "engine_version": tax_engine.__version__,
        "rule_set_version": get_settings().rule_set_version,
    }


def init_sentry(dsn: str | None, env: str) -> None:
    if not dsn:
        return
    import sentry_sdk

    sentry_sdk.init(dsn=dsn, environment=env, traces_sample_rate=0.0)  # PII desligado por padrão


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_json)
    init_sentry(settings.sentry_dsn, settings.app_env)

    app = FastAPI(
        title="Copiloto Tributário API",
        version=API_VERSION,
        description="Simulação do impacto da reforma tributária (CBS/IBS). Dados sintéticos.",
    )
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def _security_and_logging(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path in ("/docs", "/redoc"):
            response.headers["Content-Security-Policy"] = DOCS_CSP
        response.headers["X-Request-ID"] = request_id
        log.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            ms=round((time.perf_counter() - started) * 1000, 1),
        )
        structlog.contextvars.clear_contextvars()
        return response

    api = APIRouter(prefix="/api/v1")
    api.include_router(health_router)
    api.include_router(auth_routes.router)
    api.include_router(tenancy_routes.router)
    for router in _feature_routers():
        api.include_router(router)
    app.include_router(api)
    return app


def _feature_routers() -> list[APIRouter]:
    """Roteadores dos módulos de domínio."""
    from app.modules.ai import router as ai_routes
    from app.modules.ingestion import router as ingestion_routes
    from app.modules.reports import router as report_routes
    from app.modules.rules import router as rules_routes
    from app.modules.simulation import router as simulation_routes
    from app.modules.validation import router as validation_routes

    return [
        ingestion_routes.router,
        validation_routes.router,
        simulation_routes.router,
        ai_routes.router,
        rules_routes.router,
        report_routes.router,
    ]


app = create_app()
