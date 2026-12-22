"""Valores monetários e alíquotas: sempre Decimal, arredondamento centralizado (SPEC §8.2)."""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Final, Literal, get_args

from pydantic import BeforeValidator

RoundingMode = Literal[
    "ROUND_HALF_EVEN",
    "ROUND_HALF_UP",
    "ROUND_HALF_DOWN",
    "ROUND_UP",
    "ROUND_DOWN",
    "ROUND_CEILING",
    "ROUND_FLOOR",
]
ROUNDING_MODES: Final[frozenset[str]] = frozenset(get_args(RoundingMode))
DEFAULT_ROUNDING: Final[RoundingMode] = "ROUND_HALF_EVEN"
DEFAULT_MONEY_PLACES: Final = 2
RATE_PLACES: Final = 6

ZERO: Final = Decimal(0)
ONE: Final = Decimal(1)


def _reject_float(value: object) -> object:
    if isinstance(value, float):
        raise ValueError("float não é aceito; use str ou Decimal")
    return value


StrictDecimal = Annotated[Decimal, BeforeValidator(_reject_float)]
"""Decimal que recusa float na entrada (pydantic converteria silenciosamente)."""


def to_decimal(value: object) -> Decimal:
    """Converte int, str ou Decimal para Decimal finito. Recusa float e bool."""
    if isinstance(value, bool | float):
        raise TypeError(f"tipo não aceito para valor decimal: {type(value).__name__}")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int | str):
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"valor decimal inválido: {value!r}") from exc
    else:
        raise TypeError(f"tipo não aceito para valor decimal: {type(value).__name__}")
    if not result.is_finite():
        raise ValueError(f"valor decimal não finito: {value!r}")
    return result


def round_money(
    value: Decimal, places: int = DEFAULT_MONEY_PLACES, mode: RoundingMode = DEFAULT_ROUNDING
) -> Decimal:
    if places < 0:
        raise ValueError("places deve ser >= 0")
    if mode not in ROUNDING_MODES:
        raise ValueError(f"modo de arredondamento inválido: {mode}")
    return value.quantize(ONE.scaleb(-places), rounding=mode)


def round_rate(value: Decimal) -> Decimal:
    """Arredonda alíquotas e percentuais exibidos nos resultados (6 casas)."""
    return round_money(value, RATE_PLACES, DEFAULT_ROUNDING)
