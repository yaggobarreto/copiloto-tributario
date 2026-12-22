from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from tax_engine import (
    CompanyProfile,
    Engine,
    InvalidInputError,
    MissingRuleError,
    OperationItem,
    Period,
    PricingInput,
    RuleSet,
    RuleSetError,
    TaxContext,
)

RuleSetFactory = Callable[..., RuleSet]
ON = date(2027, 3, 1)
D = Decimal


def _item(gross: str = "100.00", **kw: Any) -> OperationItem:
    return OperationItem(gross_amount=D(gross), **kw)


def _engine(make_rule_set: RuleSetFactory, **kw: Any) -> Engine:
    return Engine(make_rule_set(**kw))


def _rate(code: str, rate: str, **kw: Any) -> dict[str, Any]:
    return {
        "code": code,
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": rate},
    } | kw


def _mode(mode: str) -> dict[str, Any]:
    return {
        "code": "PRICING_TAX_MODE",
        "kind": "regime_param",
        "valid_from": "2027-01-01",
        "parameters": {"mode": mode},
    }


# ----- calculate_item --------------------------------------------------------------


def test_item_standard(make_rule_set: RuleSetFactory) -> None:
    result = _engine(make_rule_set).calculate_item(_item("200.00"), ON)
    assert result.base == D("200.00")
    assert result.cbs_amount == D("20.00")
    assert result.ibs_state_amount == D("10.00")
    assert result.ibs_city_amount == D("4.00")
    assert result.ibs_amount == D("14.00")
    assert result.total_tax == D("34.00")
    assert result.cbs_effective_rate == D("0.1")
    assert result.ibs_effective_rate == D("0.07")
    assert not result.exempt
    assert result.rule_set_version == "test.1"
    assert result.engine_version
    assert {r.code for r in result.trace} == {
        "CBS_STANDARD_RATE",
        "IBS_STATE_RATE",
        "IBS_CITY_RATE",
    }


def test_item_with_discount_and_reduction(make_rule_set: RuleSetFactory) -> None:
    engine = _engine(
        make_rule_set,
        extra=[
            {
                "code": "RED",
                "kind": "reduction",
                "valid_from": "2027-01-01",
                "criteria": {"c_class_trib": ["200000"]},
                "parameters": {"reduction_pct": "0.6"},
            }
        ],
    )
    result = engine.calculate_item(
        _item("120.00", discount_amount=D("20.00"), c_class_trib="200000"), ON
    )
    assert result.base == D("100.00")
    assert result.reduction_pct == D("0.6")
    assert result.cbs_amount == D("4.00")
    assert result.ibs_amount == D("2.80")
    assert "RED" in {r.code for r in result.trace}
    plain = engine.calculate_item(_item("100.00", c_class_trib="000001"), ON)
    assert plain.reduction_pct == 0


def test_item_exemption_zeroes_everything(make_rule_set: RuleSetFactory) -> None:
    engine = _engine(
        make_rule_set,
        rules=[
            {
                "code": "EX",
                "kind": "exemption",
                "valid_from": "2027-01-01",
                "criteria": {"ncm_prefixes": ["0401"]},
                "parameters": {},
            }
        ],
    )
    result = engine.calculate_item(_item("100.00", ncm="04012010"), ON)
    assert result.exempt
    assert result.total_tax == 0
    with pytest.raises(MissingRuleError, match="CBS_STANDARD_RATE"):
        engine.calculate_item(_item("100.00", ncm="19059090"), ON)


def test_item_state_specific_rate(make_rule_set: RuleSetFactory) -> None:
    engine = _engine(
        make_rule_set, extra=[_rate("IBS_STATE_RATE", "0.0600", criteria={"states": ["RJ"]})]
    )
    rj = engine.calculate_item(_item(), ON, context=TaxContext(state="RJ"))
    sp = engine.calculate_item(_item(), ON, context=TaxContext(state="SP"))
    assert rj.ibs_state_amount == D("6.00")
    assert sp.ibs_state_amount == D("5.00")


def test_rounding_rule(make_rule_set: RuleSetFactory) -> None:
    rounding = {
        "code": "ROUNDING",
        "kind": "regime_param",
        "valid_from": "2027-01-01",
        "parameters": {"mode": "ROUND_HALF_UP", "places": "2"},
    }
    engine = _engine(make_rule_set, extra=[rounding])
    # 0.05 × 0.10 = 0.005 -> HALF_UP 0.01 (HALF_EVEN daria 0.00)
    result = engine.calculate_item(_item("0.05"), ON)
    assert result.cbs_amount == D("0.01")
    assert "ROUNDING" in {r.code for r in result.trace}
    default = _engine(make_rule_set).calculate_item(_item("0.05"), ON)
    assert default.cbs_amount == D("0.00")


@pytest.mark.parametrize(
    "params",
    [
        {"mode": "ROUND_HALF_UP", "places": "2.5"},
        {"mode": "ROUND_HALF_UP", "places": "9"},
        {"mode": "BANKERS", "places": "2"},
    ],
)
def test_invalid_rounding_rule(make_rule_set: RuleSetFactory, params: dict[str, str]) -> None:
    engine = _engine(
        make_rule_set,
        extra=[
            {
                "code": "ROUNDING",
                "kind": "regime_param",
                "valid_from": "2027-01-01",
                "parameters": params,
            }
        ],
    )
    with pytest.raises(RuleSetError):
        engine.calculate_item(_item(), ON)


def test_rate_out_of_range(make_rule_set: RuleSetFactory) -> None:
    engine = _engine(
        make_rule_set, extra=[_rate("CBS_STANDARD_RATE", "1.5", criteria={"states": ["SP"]})]
    )
    with pytest.raises(RuleSetError, match="entre 0 e 1"):
        engine.calculate_item(_item(), ON, context=TaxContext(state="SP"))


def test_missing_rule(make_rule_set: RuleSetFactory) -> None:
    incomplete = [_rate("CBS_STANDARD_RATE", "0.1"), _rate("IBS_STATE_RATE", "0.1")]
    with pytest.raises(MissingRuleError, match="IBS_CITY_RATE"):
        _engine(make_rule_set, rules=incomplete).calculate_item(_item(), ON)
    with pytest.raises(MissingRuleError):
        _engine(make_rule_set).calculate_item(_item(), date(2026, 12, 31))


def test_draft_rule_set(make_rule_set: RuleSetFactory) -> None:
    draft = make_rule_set(status="draft")
    with pytest.raises(RuleSetError, match="publicados"):
        Engine(draft)
    assert Engine(draft, allow_draft=True).calculate_item(_item(), ON).total_tax == D("17.00")


def test_operation_item_validation() -> None:
    with pytest.raises(ValueError, match="desconto"):
        _item("10.00", discount_amount=D("11.00"))
    with pytest.raises(ValueError, match="float"):
        OperationItem.model_validate({"gross_amount": 10.5})
    with pytest.raises(ValueError, match="período"):
        Period(start=date(2027, 2, 1), end=date(2027, 1, 1))


def test_determinism(seed_engine: Engine) -> None:
    item = _item("987.65", c_class_trib="200000")
    first = seed_engine.calculate_item(item, ON).model_dump_json()
    assert first == seed_engine.calculate_item(item, ON).model_dump_json()


# ----- compare_regimes ---------------------------------------------------------------

PERIOD = Period(start=date(2027, 1, 1), end=date(2027, 1, 31))
JAN = date(2027, 1, 15)


def test_regime_non_simples_only_regular(seed_engine: Engine) -> None:
    profile = CompanyProfile(regime="real", state="SP", sector_profile="comercio")
    result = seed_engine.compare_regimes(
        profile,
        PERIOD,
        sales=[_item("1000.00", issue_date=JAN, counterparty_is_business=True)],
        purchases=[_item("500.00", issue_date=JAN, counterparty_regime="regular")],
    )
    assert [s.scenario for s in result.scenarios] == ["regular"]
    regular = result.scenarios[0]
    assert regular.debit_cbs == D("88.00")
    assert regular.credit_cbs == D("44.00")
    assert regular.net_total == D("44.50")
    assert result.lowest_burden == "regular"
    assert result.most_competitive == "regular"
    assert any("fora do Simples" in w for w in result.warnings)


def test_regime_warnings_and_edge_cases(seed_engine: Engine) -> None:
    profile = CompanyProfile(regime="simples", state="SP", sector_profile="comercio")
    result = seed_engine.compare_regimes(
        profile,
        PERIOD,
        sales=[_item("100.00"), _item("100.00", issue_date=date(2027, 3, 1))],
        purchases=[_item("50.00", issue_date=JAN)],
    )
    text = " | ".join(result.warnings)
    assert "sem data" in text
    assert "fora do período" in text
    assert "sem regime do fornecedor" in text
    assert result.most_competitive is None
    assert all(s.revenue == D("100.00") for s in result.scenarios)
    assert all(s.credit_cbs == 0 for s in result.scenarios)

    empty = seed_engine.compare_regimes(profile, PERIOD, sales=[], purchases=[])
    assert all(s.effective_rate == 0 for s in empty.scenarios)
    assert any("nenhuma venda" in w for w in empty.warnings)
    assert all(f.value == 0 for f in empty.factors)


def test_regime_service_sector_uses_specific_simples_rate(seed_engine: Engine) -> None:
    profile = CompanyProfile(regime="simples", state="SP", sector_profile="servicos")
    result = seed_engine.compare_regimes(
        profile, PERIOD, sales=[_item("1000.00", issue_date=JAN)], purchases=[]
    )
    padrao = next(s for s in result.scenarios if s.scenario == "simples_padrao")
    assert padrao.debit_cbs == D("35.00")


# ----- pricing -------------------------------------------------------------------------


def _pricing(**kw: Any) -> PricingInput:
    return PricingInput(reference_date=ON, unit_cost=D("70.00"), **kw)


def _rules_without_mode(make_rule_set: RuleSetFactory) -> list[dict[str, Any]]:
    return [
        r.model_dump(mode="json") for r in make_rule_set().rules if r.code != "PRICING_TAX_MODE"
    ]


def test_price_for_target_margin_por_fora(make_rule_set: RuleSetFactory) -> None:
    engine = _engine(make_rule_set)  # alíquota efetiva total 0.17
    result = engine.price_for_target_margin(
        _pricing(variable_expenses_pct=D("0.10"), target_margin_pct=D("0.20"))
    )
    assert result.mode == "por_fora"
    assert result.price_without_tax == D("100.00")
    assert result.final_price == D("117.00")
    assert result.tax_amount == D("17.00")
    assert result.variable_expenses_amount == D("10.00")
    assert result.margin_amount == D("20.00")
    assert result.margin_pct == D("0.2")
    assert "PRICING_TAX_MODE" in {r.code for r in result.trace}


def test_margin_at_price_por_fora(make_rule_set: RuleSetFactory) -> None:
    result = _engine(make_rule_set).margin_at_price(
        _pricing(variable_expenses_pct=D("0.10"), price=D("117.00"))
    )
    assert result.price_without_tax == D("100.00")
    assert result.margin_amount == D("20.00")
    assert result.margin_pct == D("0.2")


def test_pricing_por_dentro(make_rule_set: RuleSetFactory) -> None:
    engine = Engine(make_rule_set(rules=[*_rules_without_mode(make_rule_set), _mode("por_dentro")]))
    result = engine.price_for_target_margin(_pricing(target_margin_pct=D("0.30")))
    # 70 / 0.7 = 100 ; 100 / (1 - 0.17) = 120.4819... -> 120.48
    assert result.final_price == D("120.48")
    assert result.tax_amount == D("20.48")
    back = engine.margin_at_price(_pricing(price=D("100") / D("0.83")))
    assert back.margin_pct == D("0.3")


def test_pricing_with_credits(make_rule_set: RuleSetFactory) -> None:
    result = _engine(make_rule_set).price_for_target_margin(
        _pricing(unit_credits=D("10.00"), target_margin_pct=D("0.40"))
    )
    assert result.net_cost == D("60.00")
    assert result.price_without_tax == D("100.00")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"target_margin_pct": D("0.95"), "variable_expenses_pct": D("0.05")}, "100%"),
        ({}, "target_margin_pct"),
        ({"target_margin_pct": D("0.1"), "unit_credits": D("80.00")}, "créditos"),
    ],
)
def test_pricing_invalid_input(
    make_rule_set: RuleSetFactory, kwargs: dict[str, Any], message: str
) -> None:
    with pytest.raises(InvalidInputError, match=message):
        _engine(make_rule_set).price_for_target_margin(_pricing(**kwargs))


def test_margin_requires_price(make_rule_set: RuleSetFactory) -> None:
    with pytest.raises(InvalidInputError, match="price"):
        _engine(make_rule_set).margin_at_price(_pricing())


@pytest.mark.parametrize(
    ("mode", "cbs_rate", "message"),
    [("misterio", "0.1", "modo inválido"), ("por_dentro", "0.95", "100%")],
)
def test_pricing_invalid_rules(
    make_rule_set: RuleSetFactory, mode: str, cbs_rate: str, message: str
) -> None:
    rules = [
        _rate("CBS_STANDARD_RATE", cbs_rate),
        _rate("IBS_STATE_RATE", "0.05"),
        _rate("IBS_CITY_RATE", "0"),
        _mode(mode),
    ]
    with pytest.raises(RuleSetError, match=message):
        Engine(make_rule_set(rules=rules)).price_for_target_margin(
            _pricing(target_margin_pct=D("0.1"))
        )


def test_pricing_requires_mode_rule(make_rule_set: RuleSetFactory) -> None:
    with pytest.raises(MissingRuleError, match="PRICING_TAX_MODE"):
        Engine(make_rule_set(rules=_rules_without_mode(make_rule_set))).price_for_target_margin(
            _pricing(target_margin_pct=D("0.1"))
        )
