from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from tax_engine import (
    InMemoryRuleRepository,
    MissingRuleError,
    RuleContext,
    RuleCriteria,
    RuleSet,
    RuleSetError,
    TaxRule,
    YamlDirectoryRuleRepository,
)
from tax_engine.rules.resolver import RuleResolver

RuleSetFactory = Callable[..., RuleSet]

ON = date(2027, 3, 1)


def _rule(**overrides: object) -> TaxRule:
    data: dict[str, object] = {
        "code": "CBS_STANDARD_RATE",
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0.1"},
    }
    data.update(overrides)
    return TaxRule.model_validate(data)


# ----- schema -------------------------------------------------------------------


def test_parameters_reject_float_and_accept_int() -> None:
    with pytest.raises(ValueError, match="float"):
        _rule(parameters={"rate": 0.088})
    rule = _rule(parameters={"places": 2, "flag": True, "mode": "x"})
    assert rule.parameters["places"] == Decimal(2)
    assert rule.parameters["flag"] is True


def test_validity_window() -> None:
    with pytest.raises(ValueError, match="valid_to"):
        _rule(valid_from="2027-02-01", valid_to="2027-01-01")
    rule = _rule(valid_from="2027-01-01", valid_to="2027-01-31")
    assert rule.is_valid_on(date(2027, 1, 31))
    assert not rule.is_valid_on(date(2027, 2, 1))
    assert not rule.is_valid_on(date(2026, 12, 31))


def test_rule_code_format() -> None:
    with pytest.raises(ValueError, match="pattern"):
        _rule(code="cbs-rate")


def test_parameter_accessors() -> None:
    rule = _rule(parameters={"rate": "0.1", "mode": "por_fora", "flag": True, "bad": "x"})
    assert rule.decimal("rate") == Decimal("0.1")
    assert rule.text("mode") == "por_fora"
    with pytest.raises(RuleSetError, match="ausente"):
        rule.decimal("missing")
    with pytest.raises(RuleSetError, match="numérico"):
        rule.decimal("flag")
    with pytest.raises(RuleSetError, match="inválido"):
        rule.decimal("bad")
    with pytest.raises(RuleSetError, match="texto"):
        rule.text("flag")


def test_applied_rule_is_serializable() -> None:
    rule = _rule(criteria={"states": ["SP"]}, parameters={"rate": "0.1", "flag": True})
    applied = rule.applied("v1")
    assert applied.criteria == {"states": ["SP"]}
    assert applied.parameters == {"flag": "true", "rate": "0.1"}
    assert applied.rule_set_version == "v1"


@pytest.mark.parametrize(
    ("criteria", "ctx", "matches"),
    [
        ({}, {}, True),
        ({"ncm_prefixes": ["1905"]}, {"ncm": "19059090"}, True),
        ({"ncm_prefixes": ["1905"]}, {"ncm": "04012010"}, False),
        ({"ncm_prefixes": ["1905"]}, {}, False),
        ({"states": ["SP", "RJ"]}, {"state": "RJ"}, True),
        ({"states": ["SP"], "regimes": ["simples"]}, {"state": "SP", "regime": "real"}, False),
        ({"c_class_trib": ["200000"]}, {"c_class_trib": "200000"}, True),
        ({"nbs_codes": ["1.01"]}, {"nbs": "1.02"}, False),
        ({"sector_profiles": ["servicos"]}, {"sector_profile": "servicos"}, True),
    ],
)
def test_criteria_matching(
    criteria: dict[str, list[str]], ctx: dict[str, str], matches: bool
) -> None:
    assert RuleCriteria.model_validate(criteria).matches(RuleContext(**ctx)) is matches


def test_criteria_specificity() -> None:
    assert RuleCriteria().specificity() == 0
    assert RuleCriteria(states=["SP"], regimes=["simples"]).specificity() == 2


# ----- conjunto -------------------------------------------------------------------


def test_duplicate_rules_rejected(make_rule_set: RuleSetFactory) -> None:
    duplicated = {
        "code": "X",
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0"},
    }
    with pytest.raises(RuleSetError, match="duplicada"):
        make_rule_set([duplicated, duplicated])


@pytest.mark.parametrize(
    "data",
    [
        None,
        {"rules": []},
        {"rule_set": {"version": "v", "description": "d", "status": "published"}, "rules": {}},
        {"rule_set": {"version": "v", "description": "d", "status": "unknown"}, "rules": []},
        {
            "rule_set": {"version": "v", "description": "d", "status": "draft"},
            "rules": [{"code": "X", "kind": "nope", "valid_from": "2027-01-01", "parameters": {}}],
        },
    ],
)
def test_invalid_rule_set_data(data: object) -> None:
    with pytest.raises(RuleSetError):
        RuleSet.from_dict(data)


def test_yaml_loading(tmp_path: Path) -> None:
    with pytest.raises(RuleSetError, match="YAML"):
        RuleSet.from_yaml_text("rule_set: [unclosed")
    with pytest.raises(RuleSetError, match="seed desconhecido"):
        RuleSet.from_seed("nao-existe")
    seed = RuleSet.from_seed("example_2027")
    assert seed.is_published
    assert "EXEMPLO" in seed.meta.description

    (tmp_path / "a.yaml").write_text(
        "rule_set: {version: a, description: d, status: draft}\nrules: []\n", encoding="utf-8"
    )
    repo = YamlDirectoryRuleRepository(tmp_path)
    assert repo.versions() == ["a"]
    assert not repo.get("a").is_published


def test_in_memory_repository(make_rule_set: RuleSetFactory) -> None:
    repo = InMemoryRuleRepository([make_rule_set(version="v1")])
    repo.add(make_rule_set(version="v2"))
    assert repo.versions() == ["v1", "v2"]
    assert repo.get("v2").version == "v2"
    with pytest.raises(RuleSetError, match="já existente"):
        repo.add(make_rule_set(version="v1"))
    with pytest.raises(RuleSetError, match="não encontrado"):
        repo.get("v3")


# ----- resolver -------------------------------------------------------------------


def _resolver(make_rule_set: RuleSetFactory, rules: list[dict[str, object]]) -> RuleResolver:
    return RuleResolver(make_rule_set(rules))


def _r(code: str = "R", **kw: object) -> dict[str, object]:
    return {
        "code": code,
        "kind": "rate",
        "valid_from": "2027-01-01",
        "parameters": {"rate": "0"},
    } | kw


def test_resolver_prefers_specific_then_priority_then_recent(
    make_rule_set: RuleSetFactory,
) -> None:
    resolver = _resolver(
        make_rule_set,
        [
            _r(parameters={"rate": "0.1"}),
            _r(parameters={"rate": "0.2"}, criteria={"states": ["SP"]}),
            _r(
                parameters={"rate": "0.3"},
                criteria={"states": ["SP"]},
                priority=200,
                valid_from="2026-06-01",
            ),
            _r(
                parameters={"rate": "0.4"},
                criteria={"states": ["SP"]},
                priority=200,
                valid_from="2027-02-01",
            ),
        ],
    )
    sp, rj = RuleContext(state="SP"), RuleContext(state="RJ")
    assert resolver.require("R", ON, sp).parameters["rate"] == "0.4"
    assert resolver.require("R", date(2027, 1, 15), sp).parameters["rate"] == "0.3"
    assert resolver.require("R", ON, rj).parameters["rate"] == "0.1"


def test_resolver_respects_validity(make_rule_set: RuleSetFactory) -> None:
    resolver = _resolver(
        make_rule_set,
        [
            _r(parameters={"rate": "0.1"}, valid_from="2026-01-01", valid_to="2026-12-31"),
            _r(parameters={"rate": "0.2"}, valid_from="2027-01-01"),
        ],
    )
    assert resolver.require("R", date(2026, 12, 31), RuleContext()).parameters["rate"] == "0.1"
    assert resolver.require("R", date(2027, 1, 1), RuleContext()).parameters["rate"] == "0.2"
    with pytest.raises(MissingRuleError) as info:
        resolver.require("R", date(2025, 1, 1), RuleContext(state="SP"))
    assert info.value.rule == "R"
    assert info.value.context["state"] == "SP"
    assert "2025-01-01" in str(info.value)


def test_resolver_find_kind(make_rule_set: RuleSetFactory) -> None:
    resolver = _resolver(
        make_rule_set,
        [
            _r(
                "RED_A",
                kind="reduction",
                parameters={"reduction_pct": "0.3"},
                criteria={"c_class_trib": ["1"]},
            ),
            _r(
                "RED_B",
                kind="reduction",
                parameters={"reduction_pct": "0.6"},
                criteria={"c_class_trib": ["1"], "states": ["SP"]},
            ),
        ],
    )
    best = resolver.find_kind("reduction", ON, RuleContext(c_class_trib="1", state="SP"))
    assert best is not None
    assert best.code == "RED_B"
    assert resolver.find_kind("reduction", ON, RuleContext(c_class_trib="2")) is None
    assert resolver.find("NOPE", ON, RuleContext()) is None
