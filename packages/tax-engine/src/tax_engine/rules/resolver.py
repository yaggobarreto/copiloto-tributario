"""Seleção de regras por vigência e critérios (SPEC §8.4).

1. Vigência: valid_from <= data e (valid_to nulo ou data <= valid_to).
2. Critérios: todos os preenchidos precisam casar.
3. Ordem: mais específica (mais critérios), maior prioridade, valid_from mais recente.
   Empate restante: código e ordem no arquivo, para ser determinístico.
4. Regra obrigatória ausente: MissingRuleError (nunca valor padrão silencioso).
"""

from collections.abc import Callable
from datetime import date

from tax_engine.errors import MissingRuleError
from tax_engine.rules.schema import RuleContext, RuleKind, RuleSet, TaxRule


def _sort_key(indexed: tuple[int, TaxRule]) -> tuple[int, int, int, str, int]:
    index, rule = indexed
    return (
        -rule.criteria.specificity(),
        -rule.priority,
        -rule.valid_from.toordinal(),
        rule.code,
        index,
    )


class RuleResolver:
    def __init__(self, rule_set: RuleSet) -> None:
        self.rule_set = rule_set

    def candidates(
        self, on: date, ctx: RuleContext, predicate: Callable[[TaxRule], bool]
    ) -> list[TaxRule]:
        matching = [
            (i, r)
            for i, r in enumerate(self.rule_set.rules)
            if predicate(r) and r.is_valid_on(on) and r.criteria.matches(ctx)
        ]
        return [r for _, r in sorted(matching, key=_sort_key)]

    def find(self, code: str, on: date, ctx: RuleContext) -> TaxRule | None:
        found = self.candidates(on, ctx, lambda r: r.code == code)
        return found[0] if found else None

    def find_kind(self, kind: RuleKind, on: date, ctx: RuleContext) -> TaxRule | None:
        found = self.candidates(on, ctx, lambda r: r.kind == kind)
        return found[0] if found else None

    def require(self, code: str, on: date, ctx: RuleContext) -> TaxRule:
        rule = self.find(code, on, ctx)
        if rule is None:
            raise MissingRuleError(
                code,
                reference_date=on,
                rule_set_version=self.rule_set.version,
                context=ctx.model_dump(),
            )
        return rule
