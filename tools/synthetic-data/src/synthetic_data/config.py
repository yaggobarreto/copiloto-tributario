"""Modelos e carregamento de perfis setoriais e dados de apoio (YAML)."""

from datetime import date
from decimal import Decimal
from functools import cache
from importlib.resources import files
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Regime = Literal["simples", "presumido", "real"]
ItemKind = Literal["product", "service"]
ErrorKind = Literal[
    "missing_cbs_ibs", "divergent_rate", "invalid_ncm", "inconsistent_total", "out_of_period"
]

# Validação (SPEC §11) que deve detectar cada erro intencional.
EXPECTED_VALIDATION: dict[str, str] = {
    "missing_cbs_ibs": "VAL-003",
    "divergent_rate": "VAL-004",
    "invalid_ncm": "VAL-006",
    "inconsistent_total": "VAL-008",
    "out_of_period": "VAL-010",
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DecimalRange(_Model):
    min: Decimal
    max: Decimal

    @model_validator(mode="after")
    def _ordered(self) -> "DecimalRange":
        if self.min > self.max:
            raise ValueError("min > max")
        return self


class IntRange(_Model):
    min: int = Field(ge=0)
    max: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> "IntRange":
        if self.min > self.max:
            raise ValueError("min > max")
        return self


class CatalogItem(_Model):
    description: str
    kind: ItemKind = "product"
    ncm: str | None = None
    nbs: str | None = None
    cfop: str | None = None
    unit: str = "UN"
    price: DecimalRange
    c_class_trib: str = "000001"
    weight: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _classification(self) -> "CatalogItem":
        if self.kind == "product" and not self.ncm:
            raise ValueError(f"produto sem NCM: {self.description}")
        if self.kind == "service" and not self.nbs:
            raise ValueError(f"serviço sem NBS: {self.description}")
        return self


class SalesConfig(_Model):
    b2b_share: Decimal = Field(ge=0, le=1)
    docs_per_month: IntRange
    b2b_customers: int = Field(default=8, ge=1)
    items: list[CatalogItem] = Field(min_length=1)


class SupplierSegment(_Model):
    name: str
    weight: int = Field(default=1, ge=1)
    suppliers: int = Field(default=1, ge=1)
    regimes: list[Regime] = Field(min_length=1)
    items: list[CatalogItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _single_kind(self) -> "SupplierSegment":
        if len({i.kind for i in self.items}) != 1:
            raise ValueError(f"segmento '{self.name}' mistura produtos e serviços")
        return self


class PurchasesConfig(_Model):
    ratio: Decimal = Field(ge=0)
    docs_per_month: IntRange
    segments: list[SupplierSegment] = Field(min_length=1)


class ErrorsConfig(_Model):
    rate: Decimal = Field(default=Decimal("0.05"), ge=0, le=1)
    mix: dict[ErrorKind, int] = Field(
        default_factory=lambda: dict.fromkeys(EXPECTED_VALIDATION, 1)  # type: ignore[arg-type]
    )


class Profile(_Model):
    name: str
    description: str
    tax_regime: Regime
    cbs_ibs_option: Literal["simples_padrao", "simples_hibrido", "regular"]
    sector_profile: Literal["comercio", "servicos", "industria"]
    cnae: str = Field(pattern=r"^\d{7}$")
    trade_name_words: list[str] = Field(min_length=1)
    states: list[str] = Field(min_length=1)
    monthly_revenue: DecimalRange
    seasonality: list[Decimal] = Field(min_length=12, max_length=12)
    sales: SalesConfig
    purchases: PurchasesConfig
    errors: ErrorsConfig = Field(default_factory=ErrorsConfig)


class RatePeriod(_Model):
    valid_from: date
    cbs: Decimal
    ibs_state: Decimal
    ibs_city: Decimal


class TaxHighlightConfig(_Model):
    """Alíquotas usadas para DESTACAR CBS/IBS nas notas sintéticas. Valores de EXEMPLO."""

    version: str
    note: str
    rates: list[RatePeriod] = Field(min_length=1)
    reductions: dict[str, Decimal] = Field(default_factory=dict)
    cst_by_c_class_trib: dict[str, str] = Field(default_factory=dict)
    divergent_rate_delta: Decimal

    def rates_for(self, on: date) -> RatePeriod:
        candidates = [r for r in self.rates if r.valid_from <= on]
        if not candidates:
            raise ValueError(f"sem alíquota de exemplo para {on.isoformat()}")
        return max(candidates, key=lambda r: r.valid_from)


class Location(_Model):
    state: str
    uf_code: str
    city: str
    city_ibge_code: str


class NamesConfig(_Model):
    company_words: list[str]
    surnames: list[str]
    legal_suffixes: list[str]
    street_names: list[str]
    firm_words: list[str]


def _load_yaml(*parts: str) -> object:
    resource = files("synthetic_data").joinpath(*parts)
    return yaml.safe_load(resource.read_text(encoding="utf-8"))


def available_profiles() -> list[str]:
    folder = files("synthetic_data").joinpath("profiles")
    return sorted(
        p.name.removesuffix(".yaml") for p in folder.iterdir() if p.name.endswith(".yaml")
    )


@cache
def load_profile(name: str) -> Profile:
    if name not in available_profiles():
        raise ValueError(
            f"perfil desconhecido: {name}. Disponíveis: {', '.join(available_profiles())}"
        )
    return Profile.model_validate(_load_yaml("profiles", f"{name}.yaml"))


@cache
def load_tax_highlight() -> TaxHighlightConfig:
    return TaxHighlightConfig.model_validate(_load_yaml("data", "tax_highlight_example.yaml"))


@cache
def load_locations() -> dict[str, Location]:
    raw = _load_yaml("data", "locations.yaml")
    if not isinstance(raw, list):
        raise TypeError("locations.yaml deve ser uma lista")
    locations = [Location.model_validate(item) for item in raw]
    return {loc.state: loc for loc in locations}


@cache
def load_names() -> NamesConfig:
    return NamesConfig.model_validate(_load_yaml("data", "names.yaml"))
