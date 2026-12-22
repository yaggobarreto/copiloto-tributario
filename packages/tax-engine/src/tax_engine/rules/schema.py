"""Estrutura de uma regra tributária e de um conjunto de regras versionado (SPEC §8.3)."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from tax_engine.errors import RuleSetError
from tax_engine.money import to_decimal

RuleKind = Literal["rate", "reduction", "exemption", "credit_policy", "regime_param"]
RuleSetStatus = Literal["draft", "published", "retired"]
ParamValue = Decimal | str | bool


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RuleContext(_Frozen):
    """Atributos da operação usados para casar critérios de regras.

    `regime` usa o vocabulário da regra consultada: regime da empresa (`simples`, `presumido`,
    `real`) para alíquotas e parâmetros de regime; opção de CBS/IBS da contraparte
    (`simples_padrao`, `simples_hibrido`, `regular`) para políticas de crédito.
    """

    ncm: str | None = None
    nbs: str | None = None
    c_class_trib: str | None = None
    regime: str | None = None
    state: str | None = None
    sector_profile: str | None = None


class RuleCriteria(_Frozen):
    """Filtros de aplicação. Todos os critérios preenchidos precisam casar."""

    ncm_prefixes: list[str] | None = None
    nbs_codes: list[str] | None = None
    c_class_trib: list[str] | None = None
    regimes: list[str] | None = None
    states: list[str] | None = None
    sector_profiles: list[str] | None = None

    def specificity(self) -> int:
        return sum(value is not None for value in self.model_dump().values())

    def matches(self, ctx: RuleContext) -> bool:
        checks: list[tuple[list[str] | None, str | None, bool]] = [
            (self.ncm_prefixes, ctx.ncm, True),
            (self.nbs_codes, ctx.nbs, False),
            (self.c_class_trib, ctx.c_class_trib, False),
            (self.regimes, ctx.regime, False),
            (self.states, ctx.state, False),
            (self.sector_profiles, ctx.sector_profile, False),
        ]
        for allowed, actual, prefix in checks:
            if allowed is None:
                continue
            if actual is None:
                return False
            if prefix:
                if not any(actual.startswith(p) for p in allowed):
                    return False
            elif actual not in allowed:
                return False
        return True

    def as_dict(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self.model_dump().items() if v is not None}


class AppliedRule(_Frozen):
    """Registro de uma regra aplicada em um cálculo (trace)."""

    code: str
    kind: RuleKind
    rule_set_version: str
    valid_from: date
    valid_to: date | None
    priority: int
    criteria: dict[str, list[str]]
    parameters: dict[str, str]


class TaxRule(_Frozen):
    code: str = Field(min_length=1, pattern=r"^[A-Z][A-Z0-9_]*$")
    kind: RuleKind
    valid_from: date
    valid_to: date | None = None
    priority: int = 100
    criteria: RuleCriteria = Field(default_factory=RuleCriteria)
    parameters: dict[str, ParamValue]

    @field_validator("parameters", mode="before")
    @classmethod
    def _no_float_parameters(cls, value: object) -> object:
        if isinstance(value, Mapping):
            converted: dict[object, object] = {}
            for key, item in value.items():
                if isinstance(item, float):
                    raise ValueError(f"parâmetro '{key}' é float; escreva-o entre aspas")
                converted[key] = (
                    Decimal(item) if isinstance(item, int) and not isinstance(item, bool) else item
                )
            return converted
        return value

    @model_validator(mode="after")
    def _validity_window(self) -> "TaxRule":
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError(f"regra {self.code}: valid_to anterior a valid_from")
        return self

    def is_valid_on(self, on: date) -> bool:
        return self.valid_from <= on and (self.valid_to is None or on <= self.valid_to)

    def decimal(self, name: str) -> Decimal:
        value = self._param(name)
        if isinstance(value, bool):
            raise RuleSetError(f"regra {self.code}: parâmetro '{name}' deveria ser numérico")
        try:
            return to_decimal(value)
        except (TypeError, ValueError) as exc:
            raise RuleSetError(f"regra {self.code}: parâmetro '{name}' inválido: {exc}") from exc

    def text(self, name: str) -> str:
        value = self._param(name)
        if not isinstance(value, str):
            raise RuleSetError(f"regra {self.code}: parâmetro '{name}' deveria ser texto")
        return value

    def _param(self, name: str) -> ParamValue:
        if name not in self.parameters:
            raise RuleSetError(f"regra {self.code}: parâmetro obrigatório '{name}' ausente")
        return self.parameters[name]

    def identity(self) -> tuple[str, date, str]:
        return (self.code, self.valid_from, self.criteria.model_dump_json())

    def applied(self, rule_set_version: str) -> AppliedRule:
        return AppliedRule(
            code=self.code,
            kind=self.kind,
            rule_set_version=rule_set_version,
            valid_from=self.valid_from,
            valid_to=self.valid_to,
            priority=self.priority,
            criteria=self.criteria.as_dict(),
            parameters={
                k: str(v).lower() if isinstance(v, bool) else str(v)
                for k, v in sorted(self.parameters.items())
            },
        )


class RuleSetMeta(_Frozen):
    version: str = Field(min_length=1)
    description: str
    status: RuleSetStatus
    source_notes: str | None = None


class RuleSet:
    """Conjunto imutável de regras com versão. Publicado = nunca editado (SPEC §8.7)."""

    def __init__(self, meta: RuleSetMeta, rules: Sequence[TaxRule]) -> None:
        seen: set[tuple[str, date, str]] = set()
        for rule in rules:
            key = rule.identity()
            if key in seen:
                raise RuleSetError(
                    f"regra duplicada no conjunto {meta.version}: {rule.code} "
                    f"a partir de {rule.valid_from.isoformat()} com os mesmos critérios"
                )
            seen.add(key)
        self.meta = meta
        self.rules: tuple[TaxRule, ...] = tuple(rules)

    @property
    def version(self) -> str:
        return self.meta.version

    @property
    def is_published(self) -> bool:
        return self.meta.status == "published"

    @classmethod
    def from_dict(cls, data: object) -> "RuleSet":
        if not isinstance(data, Mapping) or "rule_set" not in data or "rules" not in data:
            raise RuleSetError("formato esperado: {rule_set: {...}, rules: [...]}")
        raw_rules = data["rules"]
        if not isinstance(raw_rules, list):
            raise RuleSetError("'rules' deve ser uma lista")
        try:
            meta = RuleSetMeta.model_validate(data["rule_set"])
            rules = [TaxRule.model_validate(r) for r in raw_rules]
        except ValidationError as exc:
            raise RuleSetError(f"conjunto de regras inválido: {exc}") from exc
        return cls(meta, rules)

    @classmethod
    def from_yaml_text(cls, text: str) -> "RuleSet":
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise RuleSetError(f"YAML inválido: {exc}") from exc
        return cls.from_dict(data)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RuleSet":
        return cls.from_yaml_text(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def from_seed(cls, name: str) -> "RuleSet":
        """Carrega um conjunto de exemplo empacotado em `tax_engine/rules/seeds/`."""
        resource = files("tax_engine.rules").joinpath("seeds", f"{name}.yaml")
        if not resource.is_file():
            raise RuleSetError(f"seed desconhecido: {name}")
        return cls.from_yaml_text(resource.read_text(encoding="utf-8"))
