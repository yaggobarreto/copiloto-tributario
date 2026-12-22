"""Erros da API no formato {"error": {"code", "message", "details"}} (SPEC §14)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from tax_engine import InvalidInputError, MissingRuleError, RuleSetError


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message
        self.details = details or {}
        self.headers = headers


def not_found(what: str = "recurso") -> AppError:
    return AppError(404, "not_found", f"{what} não encontrado")


def forbidden(message: str = "sem permissão para esta ação") -> AppError:
    return AppError(403, "forbidden", message)


def unauthorized(message: str = "autenticação necessária") -> AppError:
    return AppError(401, "unauthorized", message, headers={"WWW-Authenticate": "Bearer"})


def _body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            _body(exc.code, exc.message, exc.details), exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": [str(p) for p in e.get("loc", ())], "msg": str(e.get("msg", ""))}
            for e in exc.errors()
        ]
        return JSONResponse(_body("validation_error", "dados inválidos", {"errors": errors}), 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed", 429: "rate_limited"}.get(
            exc.status_code, "http_error"
        )
        return JSONResponse(_body(code, str(exc.detail)), exc.status_code)

    @app.exception_handler(MissingRuleError)
    async def _missing_rule(_: Request, exc: MissingRuleError) -> JSONResponse:
        return JSONResponse(
            _body("missing_rule", str(exc), {"rule": exc.rule, "rule_set": exc.rule_set_version}),
            422,
        )

    @app.exception_handler(InvalidInputError)
    async def _invalid_input(_: Request, exc: InvalidInputError) -> JSONResponse:
        return JSONResponse(_body("invalid_input", str(exc)), 422)

    @app.exception_handler(RuleSetError)
    async def _rule_set(_: Request, exc: RuleSetError) -> JSONResponse:
        return JSONResponse(_body("rule_set_error", str(exc)), 422)
