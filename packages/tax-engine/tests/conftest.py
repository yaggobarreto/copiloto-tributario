from collections.abc import Callable
from typing import Any

import pytest

from tax_engine import Engine, RuleSet

BASE_RULES: list[dict[str, Any]] = [
    {
        "code": "CBS_STANDARD_RATE",
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0.1000"},
    },
    {
        "code": "IBS_STATE_RATE",
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0.0500"},
    },
    {
        "code": "IBS_CITY_RATE",
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0.0200"},
    },
    {
        "code": "PRICING_TAX_MODE",
        "kind": "regime_param",
        "valid_from": "2027-01-01",
        "parameters": {"mode": "por_fora"},
    },
]

RuleSetFactory = Callable[..., RuleSet]


def build_rule_set(
    rules: list[dict[str, Any]] | None = None,
    *,
    extra: list[dict[str, Any]] | None = None,
    status: str = "published",
    version: str = "test.1",
) -> RuleSet:
    return RuleSet.from_dict(
        {
            "rule_set": {"version": version, "description": "teste", "status": status},
            "rules": (BASE_RULES if rules is None else rules) + (extra or []),
        }
    )


@pytest.fixture
def make_rule_set() -> RuleSetFactory:
    return build_rule_set


@pytest.fixture(scope="session")
def seed_engine() -> Engine:
    return Engine(RuleSet.from_seed("example_2027"))
