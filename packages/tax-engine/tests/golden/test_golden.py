"""Executa os casos golden de `tests/golden/*.yaml` (SPEC §19.1)."""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from tax_engine import CompanyProfile, Engine, OperationItem, Period, PricingInput, RuleSet

GOLDEN_DIR = Path(__file__).parent


def _load() -> list[dict[str, Any]]:
    return [
        yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(GOLDEN_DIR.glob("*.yaml"))
    ]


def _cases(section: str) -> list[Any]:
    return [
        pytest.param(doc["rule_set"], case, id=f"{doc['rule_set']}-{case['name']}")
        for doc in _load()
        for case in doc.get(section, [])
    ]


def _engine(name: str) -> Engine:
    return Engine(RuleSet.from_seed(name))


def _check(result: Any, expected: dict[str, Any]) -> None:
    for field, value in expected.items():
        actual = getattr(result, field)
        if isinstance(value, bool):
            assert actual is value, field
        else:
            assert actual == Decimal(str(value)), f"{field}: {actual} != {value}"


@pytest.mark.parametrize(("rule_set", "case"), _cases("item"))
def test_item_golden(rule_set: str, case: dict[str, Any]) -> None:
    result = _engine(rule_set).calculate_item(OperationItem(**case["input"]), case["date"])
    _check(result, case["expected"])


@pytest.mark.parametrize(("rule_set", "case"), _cases("pricing"))
def test_pricing_golden(rule_set: str, case: dict[str, Any]) -> None:
    engine = _engine(rule_set)
    method = getattr(engine, case["mode"])
    _check(method(PricingInput(**case["input"])), case["expected"])


@pytest.mark.parametrize(("rule_set", "case"), _cases("regime"))
def test_regime_golden(rule_set: str, case: dict[str, Any]) -> None:
    result = _engine(rule_set).compare_regimes(
        CompanyProfile(**case["profile"]),
        Period(**case["period"]),
        [OperationItem(**i) for i in case["sales"]],
        [OperationItem(**i) for i in case["purchases"]],
    )
    expected = case["expected"]
    assert result.lowest_burden == expected["lowest_burden"]
    assert result.most_competitive == expected["most_competitive"]
    by_name = {s.scenario: s for s in result.scenarios}
    for name, values in expected["scenarios"].items():
        _check(by_name[name], values)
    factors = {f.code: f.value for f in result.factors}
    for code, value in expected["factors"].items():
        assert factors[code] == Decimal(value), code
