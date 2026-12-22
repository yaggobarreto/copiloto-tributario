"""Validação de identificadores fiscais brasileiros (CNPJ e chave de acesso)."""

import re

_CNPJ_W1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_W2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_RE = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_KEY_RE = re.compile(r"^[0-9]{44}$")


def _cnpj_digit(body: str, weights: tuple[int, ...]) -> str:
    remainder = sum((ord(c) - 48) * w for c, w in zip(body, weights, strict=True)) % 11
    return "0" if remainder < 2 else str(11 - remainder)


def normalize_cnpj(value: str) -> str:
    return re.sub(r"[.\-/\s]", "", value).upper()


def is_valid_cnpj(cnpj: str) -> bool:
    """Valida CNPJ numérico ou alfanumérico (módulo 11)."""
    if not _CNPJ_RE.match(cnpj) or len(set(cnpj)) == 1:
        return False
    first = _cnpj_digit(cnpj[:12], _CNPJ_W1)
    return cnpj[12:] == first + _cnpj_digit(cnpj[:12] + first, _CNPJ_W2)


def is_valid_access_key(key: str) -> bool:
    if not _KEY_RE.match(key):
        return False
    total, weight = 0, 2
    for c in reversed(key[:43]):
        total += int(c) * weight
        weight = 2 if weight == 9 else weight + 1
    dv = 11 - (total % 11)
    return key[43] == ("0" if dv >= 10 else str(dv))


def mask_cnpj(cnpj: str | None) -> str:
    """Mascara para logs: 12.345.***/****-90."""
    if not cnpj or len(cnpj) != 14:
        return "***"
    return f"{cnpj[:2]}.{cnpj[2:5]}.***/****-{cnpj[12:]}"
