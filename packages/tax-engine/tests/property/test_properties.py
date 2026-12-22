"""Testes de propriedade do motor (SPEC §19.1)."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from tax_engine import Engine, OperationItem, PricingInput, RuleSet
from tax_engine.money import ZERO
from tests_helpers import rule_set_with_rates

ON = date(2027, 6, 1)
ENGINE = Engine(RuleSet.from_seed("example_2027"))

money = st.decimals(min_value=0, max_value=10**9, places=2, allow_nan=False, allow_infinity=False)
rates = st.decimals(min_value=0, max_value=1, places=4, allow_nan=False, allow_infinity=False)
c_class = st.sampled_from([None, "000001", "200000", "400000"])

RuleSetBuilder = Callable[..., RuleSet]


@given(money, money, c_class)
def test_tax_never_negative(gross: Decimal, discount_seed: Decimal, cls: str | None) -> None:
    discount = min(discount_seed, gross)
    item = OperationItem(gross_amount=gross, discount_amount=discount, c_class_trib=cls)
    result = ENGINE.calculate_item(item, ON)
    assert result.cbs_amount >= 0
    assert result.ibs_state_amount >= 0
    assert result.ibs_city_amount >= 0
    assert result.total_tax == result.cbs_amount + result.ibs_amount


@given(c_class)
def test_zero_base_zero_tax(cls: str | None) -> None:
    result = ENGINE.calculate_item(OperationItem(gross_amount=ZERO, c_class_trib=cls), ON)
    assert result.total_tax == 0


@given(money, rates, rates)
def test_higher_rate_never_lower_tax(base: Decimal, r1: Decimal, r2: Decimal) -> None:
    low, high = sorted((r1, r2))
    item = OperationItem(gross_amount=base)
    tax_low = Engine(rule_set_with_rates(low)).calculate_item(item, ON).cbs_amount
    tax_high = Engine(rule_set_with_rates(high)).calculate_item(item, ON).cbs_amount
    assert tax_low <= tax_high


@given(money, money)
def test_higher_base_never_lower_tax(a: Decimal, b: Decimal) -> None:
    low, high = sorted((a, b))
    assert (
        ENGINE.calculate_item(OperationItem(gross_amount=low), ON).total_tax
        <= ENGINE.calculate_item(OperationItem(gross_amount=high), ON).total_tax
    )


@settings(max_examples=200)
@given(
    st.decimals(min_value=1, max_value=10**6, places=2, allow_nan=False, allow_infinity=False),
    st.decimals(min_value=0, max_value="0.4", places=2, allow_nan=False, allow_infinity=False),
    st.decimals(min_value="0.01", max_value="0.5", places=2, allow_nan=False, allow_infinity=False),
)
def test_price_margin_round_trip(cost: Decimal, expenses: Decimal, margin: Decimal) -> None:
    priced = ENGINE.price_for_target_margin(
        PricingInput(
            reference_date=ON,
            unit_cost=cost,
            variable_expenses_pct=expenses,
            target_margin_pct=margin,
        )
    )
    back = ENGINE.margin_at_price(
        PricingInput(
            reference_date=ON,
            unit_cost=cost,
            variable_expenses_pct=expenses,
            price=priced.final_price,
        )
    )
    # O preço final é arredondado em centavos; a margem recuperada difere no máximo por isso.
    tolerance = Decimal("0.01") / priced.price_without_tax + Decimal("0.000002")
    assert abs(back.margin_pct - margin) <= tolerance
    assert priced.final_price >= priced.price_without_tax
