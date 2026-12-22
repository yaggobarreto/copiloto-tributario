from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from tax_engine.money import StrictDecimal, round_money, round_rate, to_decimal


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Decimal("0.005"), "0.00"), (Decimal("0.015"), "0.02"), (Decimal("2.675"), "2.68")],
)
def test_round_half_even_default(value: Decimal, expected: str) -> None:
    assert round_money(value) == Decimal(expected)


def test_round_modes_and_places() -> None:
    assert round_money(Decimal("0.005"), mode="ROUND_HALF_UP") == Decimal("0.01")
    assert round_money(Decimal("1.239"), 1, "ROUND_DOWN") == Decimal("1.2")
    assert round_rate(Decimal("0.12345678")) == Decimal("0.123457")


def test_round_rejects_bad_arguments() -> None:
    with pytest.raises(ValueError, match="places"):
        round_money(Decimal(1), -1)
    with pytest.raises(ValueError, match="modo"):
        round_money(Decimal(1), 2, "BANKERS")  # type: ignore[arg-type]


def test_to_decimal() -> None:
    assert to_decimal("0.0880") == Decimal("0.0880")
    assert to_decimal(3) == Decimal(3)
    assert to_decimal(Decimal("1.5")) == Decimal("1.5")
    for bad in (0.1, True, None, [1]):
        with pytest.raises(TypeError):
            to_decimal(bad)
    for bad_text in ("abc", "NaN", "Infinity"):
        with pytest.raises(ValueError, match="decimal"):
            to_decimal(bad_text)


class _Model(BaseModel):
    value: StrictDecimal


def test_strict_decimal_rejects_float() -> None:
    assert _Model(value=Decimal("1.10")).value == Decimal("1.10")
    assert _Model.model_validate({"value": "2.5"}).value == Decimal("2.5")
    with pytest.raises(ValidationError, match="float"):
        _Model.model_validate({"value": 0.1})
