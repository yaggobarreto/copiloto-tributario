"""Estado de uma execução de cálculo: resolver, trace de regras e avisos."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from tax_engine.errors import RuleSetError
from tax_engine.money import (
    DEFAULT_MONEY_PLACES,
    DEFAULT_ROUNDING,
    ONE,
    ROUNDING_MODES,
    ZERO,
    RoundingMode,
    round_money,
)
from tax_engine.rules.resolver import RuleResolver
from tax_engine.rules.schema import RuleContext, TaxRule

ROUNDING_RULE = "ROUNDING"


@dataclass(frozen=True)
class Rounding:
    places: int
    mode: RoundingMode

    def __call__(self, value: Decimal) -> Decimal:
        return round_money(value, self.places, self.mode)


@dataclass
class Calculation:
    resolver: RuleResolver
    engine_version: str
    warnings: list[str] = field(default_factory=list)
    _rules: dict[tuple[str, date, str], TaxRule] = field(default_factory=dict)

    def use(self, rule: TaxRule) -> TaxRule:
        self._rules.setdefault(rule.identity(), rule)
        return rule

    def require(self, code: str, on: date, ctx: RuleContext) -> TaxRule:
        return self.use(self.resolver.require(code, on, ctx))

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def rounding(self, on: date, ctx: RuleContext) -> Rounding:
        """Arredondamento definido por regra; sem regra, ROUND_HALF_EVEN com 2 casas (SPEC §8.2)."""
        rule = self.resolver.find(ROUNDING_RULE, on, ctx)
        if rule is None:
            return Rounding(DEFAULT_MONEY_PLACES, DEFAULT_ROUNDING)
        self.use(rule)
        places = rule.decimal("places")
        mode = rule.text("mode")
        if places != places.to_integral_value() or not ZERO <= places <= 6:
            raise RuleSetError(f"regra {rule.code}: 'places' deve ser inteiro entre 0 e 6")
        if mode not in ROUNDING_MODES:
            raise RuleSetError(f"regra {rule.code}: modo de arredondamento inválido: {mode}")
        return Rounding(int(places), mode)  # type: ignore[arg-type]

    def meta(self) -> dict[str, Any]:
        version = self.resolver.rule_set.version
        return {
            "engine_version": self.engine_version,
            "rule_set_version": version,
            "trace": [r.applied(version) for r in self._rules.values()],
            "warnings": list(self.warnings),
        }


def fraction(rule: TaxRule, name: str) -> Decimal:
    """Parâmetro numérico que precisa estar entre 0 e 1 (alíquotas e percentuais)."""
    value = rule.decimal(name)
    if not ZERO <= value <= ONE:
        raise RuleSetError(f"regra {rule.code}: '{name}' deve estar entre 0 e 1 (recebido {value})")
    return value
