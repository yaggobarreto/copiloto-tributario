"""Formatação pt-BR e verificador de números do texto da IA (SPEC §13.2).

O verificador extrai todos os números do texto e exige que cada um exista nos fatos de entrada
(com tolerância só de arredondamento para menos casas decimais).
"""

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"^\d{1,3}(?:\.\d{3})+$")


def brl(value: Decimal) -> str:
    q = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if q < 0 else ""
    integer, cents = f"{abs(q):.2f}".split(".")
    groups = f"{int(integer):,}".replace(",", ".")
    return f"{sign}R$ {groups},{cents}"


def pct(fraction: Decimal, places: int = 2) -> str:
    value = (fraction * 100).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    text = f"{value:.{places}f}".replace(".", ",")
    return f"{text}%"


def parse_number(token: str) -> Decimal | None:
    raw = token
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif _THOUSANDS.match(raw):
        raw = raw.replace(".", "")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def numbers_in(text: str) -> list[Decimal]:
    values = []
    for token in _NUMBER.findall(text):
        value = parse_number(token)
        if value is not None:
            values.append(value)
    return values


def _variants(value: Decimal) -> set[Decimal]:
    value = abs(value)
    out = {value.normalize()}
    for places in (0, 1, 2):
        out.add(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP).normalize())
    return out


def allowed_numbers(texts: Iterable[str]) -> set[Decimal]:
    allowed: set[Decimal] = set()
    for text in texts:
        for value in numbers_in(text):
            allowed |= _variants(value)
    return allowed


def unknown_numbers(text: str, allowed: set[Decimal]) -> list[Decimal]:
    return [v for v in numbers_in(text) if abs(v).normalize() not in allowed]
