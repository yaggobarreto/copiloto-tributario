"""Paginação por cursor (SPEC §14): cursor opaco com a chave de ordenação do último item."""

import base64
import json
from typing import Any

from pydantic import BaseModel

from app.core.errors import AppError

MAX_LIMIT = 200


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def encode_cursor(values: list[Any]) -> str:
    raw = json.dumps(values, default=str, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> list[Any] | None:
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, json.JSONDecodeError) as exc:
        raise AppError(400, "invalid_cursor", "cursor inválido") from exc
    if not isinstance(values, list):
        raise AppError(400, "invalid_cursor", "cursor inválido")
    return values


def clamp_limit(limit: int) -> int:
    return max(1, min(limit, MAX_LIMIT))
