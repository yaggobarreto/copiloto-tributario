"""Erros do motor de regras."""

from collections.abc import Mapping
from datetime import date


class TaxEngineError(Exception):
    """Base de todos os erros do motor."""


class RuleSetError(TaxEngineError):
    """Conjunto de regras inválido, ou regra com parâmetro ausente ou malformado."""


class InvalidInputError(TaxEngineError, ValueError):
    """Entrada de cálculo inválida."""


class MissingRuleError(TaxEngineError):
    """Regra obrigatória não encontrada. O motor nunca assume valor padrão silenciosamente."""

    def __init__(
        self,
        rule: str,
        *,
        reference_date: date,
        rule_set_version: str,
        context: Mapping[str, object] | None = None,
    ) -> None:
        self.rule = rule
        self.reference_date = reference_date
        self.rule_set_version = rule_set_version
        self.context = dict(context or {})
        filled = {k: v for k, v in self.context.items() if v is not None}
        super().__init__(
            f"regra obrigatória '{rule}' não encontrada no conjunto {rule_set_version} "
            f"para {reference_date.isoformat()} (contexto: {filled})"
        )
