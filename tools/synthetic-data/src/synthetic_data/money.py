"""Valores monetários com Decimal (float proibido, SPEC §8.2)."""

import random
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")
QTY = Decimal("0.0001")


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def q4(value: Decimal) -> Decimal:
    return value.quantize(QTY, rounding=ROUND_HALF_EVEN)


def random_amount(rng: random.Random, low: Decimal, high: Decimal) -> Decimal:
    """Valor aleatório em centavos entre low e high (inclusive)."""
    lo, hi = int(low * 100), int(high * 100)
    return Decimal(rng.randint(lo, hi)) / 100


def random_factor(rng: random.Random, low: str, high: str) -> Decimal:
    """Fator aleatório com 3 casas entre low e high (ex.: jitter de 0.700 a 1.300)."""
    lo, hi = int(Decimal(low) * 1000), int(Decimal(high) * 1000)
    return Decimal(rng.randint(lo, hi)) / 1000


def fmt(value: Decimal, places: int = 2) -> str:
    """Formata para o XML (ponto decimal, casas fixas)."""
    return f"{value:.{places}f}"
