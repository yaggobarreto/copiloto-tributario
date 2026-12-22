"""Ponto de entrada da API."""

from fastapi import APIRouter, FastAPI

import tax_engine

from .config import get_settings

api_v1 = APIRouter(prefix="/api/v1")


@api_v1.get("/health", tags=["infra"])
def health() -> dict[str, str]:
    return {"status": "ok", "engine_version": tax_engine.__version__}


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Copiloto Tributário API", version="0.1.0", debug=settings.app_env == "development"
    )
    app.include_router(api_v1)
    return app


app = create_app()
