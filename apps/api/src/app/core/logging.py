"""Logs estruturados (structlog) sem dados sensíveis (SPEC §17).

CNPJs (14 dígitos) são mascarados; tokens, senhas e XML nunca devem ser logados.
"""

import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

from app.core.br_ids import mask_cnpj

_CNPJ = re.compile(r"\b\d{14}\b")
_SENSITIVE_KEYS = {"password", "token", "access_token", "refresh_token", "authorization", "xml"}


def _mask(value: Any) -> Any:
    if isinstance(value, str):
        return _CNPJ.sub(lambda m: mask_cnpj(m.group(0)), value)
    return value


def scrub(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in list(event):
        if key.lower() in _SENSITIVE_KEYS:
            event[key] = "***"
        else:
            event[key] = _mask(event[key])
    return event


def configure_logging(json_output: bool) -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    renderer: Any = (
        structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            scrub,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "app") -> Any:
    return structlog.get_logger(name)
