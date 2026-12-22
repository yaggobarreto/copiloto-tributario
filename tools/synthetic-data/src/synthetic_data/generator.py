"""Geração determinística de empresas e documentos fiscais sintéticos.

Toda aleatoriedade vem de um `random.Random` semeado: mesma semente = mesmos dados.
Nada depende do relógio do sistema.
"""

import calendar
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import cache
from typing import Literal

from synthetic_data.config import (
    EXPECTED_VALIDATION,
    CatalogItem,
    ErrorKind,
    Location,
    NamesConfig,
    Profile,
    Regime,
    SupplierSegment,
    TaxHighlightConfig,
    load_locations,
    load_names,
    load_profile,
    load_tax_highlight,
)
from synthetic_data.identifiers import build_access_key, generate_cnpj
from synthetic_data.money import q2, q4, random_amount, random_factor
from tax_engine import Engine, ItemTaxResult, OperationItem, RuleSet, TaxContext

GENERATOR_VERSION = "0.1.0"
BRT = timezone(timedelta(hours=-3))
CRT_BY_REGIME: dict[str, int] = {"simples": 1, "presumido": 3, "real": 3}
MODEL_BY_DOC_TYPE: dict[str, str] = {"nfe": "55", "nfce": "65", "nfse": "99"}
WHOLE_UNITS_EXCEPT = frozenset({"KG"})

DocType = Literal["nfe", "nfce", "nfse"]
Direction = Literal["outbound", "inbound"]


@dataclass(frozen=True, order=True)
class YearMonth:
    year: int
    month: int

    @classmethod
    def parse(cls, value: str) -> "YearMonth":
        year, month = value.split("-")
        ym = cls(int(year), int(month))
        if not 1 <= ym.month <= 12:
            raise ValueError(f"mês inválido: {value}")
        return ym

    def plus(self, months: int) -> "YearMonth":
        index = self.year * 12 + (self.month - 1) + months
        return YearMonth(index // 12, index % 12 + 1)

    @property
    def days(self) -> int:
        return calendar.monthrange(self.year, self.month)[1]

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class Party:
    cnpj: str
    legal_name: str
    trade_name: str
    regime: Regime
    location: Location
    street: str
    street_number: int

    @property
    def crt(self) -> int:
        return CRT_BY_REGIME[self.regime]


@dataclass(frozen=True)
class Company:
    party: Party
    profile: str
    tax_regime: Regime
    cbs_ibs_option: str
    sector_profile: str
    cnae: str
    is_synthetic: bool = True

    def to_dict(self) -> dict[str, object]:
        p = self.party
        return {
            "cnpj": p.cnpj,
            "legal_name": p.legal_name,
            "trade_name": p.trade_name,
            "state": p.location.state,
            "city_ibge_code": p.location.city_ibge_code,
            "tax_regime": self.tax_regime,
            "cbs_ibs_option": self.cbs_ibs_option,
            "main_activity_cnae": self.cnae,
            "sector_profile": self.sector_profile,
            "profile": self.profile,
            "is_synthetic": self.is_synthetic,
        }


@dataclass
class Item:
    number: int
    code: str
    description: str
    kind: str
    ncm: str | None
    nbs: str | None
    cfop: str | None
    unit: str
    quantity: Decimal
    unit_price: Decimal
    gross: Decimal
    discount: Decimal
    c_class_trib: str
    cst: str
    reduction: Decimal = Decimal(0)
    cbs_rate: Decimal = Decimal(0)
    ibs_state_rate: Decimal = Decimal(0)
    ibs_city_rate: Decimal = Decimal(0)
    cbs_amount: Decimal = Decimal(0)
    ibs_state_amount: Decimal = Decimal(0)
    ibs_city_amount: Decimal = Decimal(0)

    @property
    def base(self) -> Decimal:
        return self.gross - self.discount

    @property
    def ibs_amount(self) -> Decimal:
        return self.ibs_state_amount + self.ibs_city_amount

    def effective(self, rate: Decimal) -> Decimal:
        return rate * (1 - self.reduction)

    def set_taxes(self, result: ItemTaxResult) -> None:
        """Copia o resultado do tax-engine (fonte única das regras)."""
        self.reduction = result.reduction_pct
        self.cbs_rate = result.cbs_rate
        self.ibs_state_rate = result.ibs_state_rate
        self.ibs_city_rate = result.ibs_city_rate
        self.cbs_amount = result.cbs_amount
        self.ibs_state_amount = result.ibs_state_amount
        self.ibs_city_amount = result.ibs_city_amount

    def apply_taxes(self, cbs: Decimal, ibs_state: Decimal, ibs_city: Decimal) -> None:
        """Recalcula com alíquotas arbitrárias (usado apenas no erro "divergent_rate")."""
        self.cbs_rate, self.ibs_state_rate, self.ibs_city_rate = cbs, ibs_state, ibs_city
        self.cbs_amount = q2(self.base * self.effective(cbs))
        self.ibs_state_amount = q2(self.base * self.effective(ibs_state))
        self.ibs_city_amount = q2(self.base * self.effective(ibs_city))


@dataclass
class Document:
    doc_type: DocType
    direction: Direction
    issuer: Party
    recipient: Party | None
    issued_at: datetime
    period: YearMonth
    items: list[Item]
    series: int = 1
    number: int = 0
    numeric_code: int = 0
    access_key: str = ""
    has_tax_group: bool = True
    declared_total: Decimal | None = None
    injected_error: ErrorKind | None = None

    @property
    def model(self) -> str:
        return MODEL_BY_DOC_TYPE[self.doc_type]

    @property
    def products_total(self) -> Decimal:
        return sum((i.gross for i in self.items), Decimal(0))

    @property
    def discount_total(self) -> Decimal:
        return sum((i.discount for i in self.items), Decimal(0))

    @property
    def items_total(self) -> Decimal:
        return self.products_total - self.discount_total

    @property
    def total(self) -> Decimal:
        return self.declared_total if self.declared_total is not None else self.items_total

    @property
    def base_total(self) -> Decimal:
        return sum((i.base for i in self.items), Decimal(0))

    @property
    def cbs_total(self) -> Decimal:
        return sum((i.cbs_amount for i in self.items), Decimal(0))

    @property
    def ibs_state_total(self) -> Decimal:
        return sum((i.ibs_state_amount for i in self.items), Decimal(0))

    @property
    def ibs_city_total(self) -> Decimal:
        return sum((i.ibs_city_amount for i in self.items), Decimal(0))

    @property
    def ibs_total(self) -> Decimal:
        return self.ibs_state_total + self.ibs_city_total


@dataclass
class CompanyDataset:
    company: Company
    customers: list[Party]
    suppliers: list[Party]
    documents: list[Document]
    start: YearMonth
    months: int


@dataclass
class Portfolio:
    firm: Party
    datasets: list[CompanyDataset] = field(default_factory=list)


@cache
def _engine(seed: str) -> Engine:
    return Engine(RuleSet.from_seed(seed))


def _chance(rng: random.Random, probability: Decimal) -> bool:
    return Decimal(rng.randrange(10_000)) < probability * 10_000


def _weighted[T](rng: random.Random, options: Sequence[T], weights: Sequence[int]) -> T:
    return rng.choices(options, weights=weights, k=1)[0]


class _PartyFactory:
    def __init__(self, rng: random.Random, names: NamesConfig, used_cnpjs: set[str]) -> None:
        self.rng, self.names, self.used = rng, names, used_cnpjs

    def cnpj(self) -> str:
        while True:
            value = generate_cnpj(self.rng)
            if value not in self.used:
                self.used.add(value)
                return value

    def make(self, label: str, regime: Regime, location: Location) -> Party:
        word = self.rng.choice(self.names.company_words)
        trade_name = f"{label} {word}"
        suffix = self.rng.choice(self.names.legal_suffixes)
        if regime == "simples" and suffix == "S/A":
            suffix = "Ltda"
        legal_name = f"{trade_name} {self.rng.choice(self.names.surnames)} {suffix}"
        return Party(
            cnpj=self.cnpj(),
            legal_name=legal_name,
            trade_name=trade_name,
            regime=regime,
            location=location,
            street=self.rng.choice(self.names.street_names),
            street_number=self.rng.randint(10, 2999),
        )


class CompanyGenerator:
    """Gera uma empresa sintética e as notas de entrada e saída de N meses."""

    def __init__(
        self,
        profile: Profile,
        rng: random.Random,
        start: YearMonth,
        months: int,
        *,
        error_rate: Decimal | None = None,
        used_cnpjs: set[str] | None = None,
        tax: TaxHighlightConfig | None = None,
        names: NamesConfig | None = None,
        locations: dict[str, Location] | None = None,
    ) -> None:
        if months < 1:
            raise ValueError("months deve ser >= 1")
        self.profile, self.rng, self.start, self.months = profile, rng, start, months
        self.error_rate = profile.errors.rate if error_rate is None else error_rate
        self.tax = tax or load_tax_highlight()
        self.engine = _engine(self.tax.rule_set_seed)
        self.locations = locations or load_locations()
        self.parties = _PartyFactory(rng, names or load_names(), used_cnpjs or set())
        self._counters: dict[tuple[str, str], int] = {}

    # ----- entidades -----------------------------------------------------

    def _location(self, state: str) -> Location:
        if state not in self.locations:
            raise ValueError(f"UF sem localização configurada: {state}")
        return self.locations[state]

    def _company(self) -> Company:
        p = self.profile
        location = self._location(self.rng.choice(p.states))
        party = self.parties.make(self.rng.choice(p.trade_name_words), p.tax_regime, location)
        return Company(
            party=party,
            profile=p.name,
            tax_regime=p.tax_regime,
            cbs_ibs_option=p.cbs_ibs_option,
            sector_profile=p.sector_profile,
            cnae=p.cnae,
        )

    # ----- itens e documentos -------------------------------------------

    def _build_item(
        self, number: int, code: str, entry: CatalogItem, budget: Decimal, outbound: bool
    ) -> Item:
        price = random_amount(self.rng, entry.price.min, entry.price.max)
        if entry.unit in WHOLE_UNITS_EXCEPT:
            quantity = max(q4(budget / price).quantize(Decimal("0.001")), Decimal("0.100"))
        else:
            quantity = max((budget / price).quantize(Decimal(1)), Decimal(1))
        gross = q2(quantity * price)
        discount = Decimal(0)
        if outbound and _chance(self.rng, Decimal("0.10")):
            discount = q2(gross * random_factor(self.rng, "0.02", "0.05"))
        cfop = entry.cfop or ("5102" if entry.kind == "product" else None)
        return Item(
            number=number,
            code=code,
            description=entry.description,
            kind=entry.kind,
            ncm=entry.ncm,
            nbs=entry.nbs,
            cfop=cfop,
            unit=entry.unit,
            quantity=q4(quantity),
            unit_price=price,
            gross=gross,
            discount=discount,
            c_class_trib=entry.c_class_trib,
            cst=self.tax.cst_by_c_class_trib.get(entry.c_class_trib, "000"),
        )

    def _pick_items(
        self, catalog: Sequence[CatalogItem], prefix: str
    ) -> list[tuple[str, CatalogItem]]:
        indexed = list(enumerate(catalog))
        first_idx, first = _weighted(self.rng, indexed, [e.weight for e in catalog])
        same_kind = [(i, e) for i, e in indexed if e.kind == first.kind and i != first_idx]
        extra = self.rng.randint(0, min(3, len(same_kind)))
        chosen = [(first_idx, first), *self.rng.sample(same_kind, extra)]
        return [(f"{prefix}{i + 1:04d}", e) for i, e in chosen]

    def _issued_at(self, ym: YearMonth) -> datetime:
        return datetime(
            ym.year,
            ym.month,
            self.rng.randint(1, ym.days),
            self.rng.randint(7, 20),
            self.rng.randint(0, 59),
            self.rng.randint(0, 59),
            tzinfo=BRT,
        )

    def _document(
        self,
        *,
        ym: YearMonth,
        budget: Decimal,
        catalog: Sequence[CatalogItem],
        code_prefix: str,
        direction: Direction,
        issuer: Party,
        recipient: Party | None,
    ) -> Document:
        picked = self._pick_items(catalog, code_prefix)
        weights = [Decimal(self.rng.randint(1, 10)) for _ in picked]
        total_weight = sum(weights, Decimal(0))
        outbound = direction == "outbound"
        items = [
            self._build_item(n, code, entry, budget * w / total_weight, outbound)
            for n, ((code, entry), w) in enumerate(zip(picked, weights, strict=True), start=1)
        ]
        kind = picked[0][1].kind
        doc_type: DocType = "nfse" if kind == "service" else ("nfe" if recipient else "nfce")
        doc = Document(
            doc_type=doc_type,
            direction=direction,
            issuer=issuer,
            recipient=recipient,
            issued_at=self._issued_at(ym),
            period=ym,
            items=items,
        )
        on = doc.issued_at.date()
        context = TaxContext(regime=issuer.regime, state=issuer.location.state)
        for item in items:
            operation = OperationItem(
                description=item.description,
                ncm=item.ncm,
                nbs=item.nbs,
                c_class_trib=item.c_class_trib,
                gross_amount=item.gross,
                discount_amount=item.discount,
            )
            item.set_taxes(self.engine.calculate_item(operation, on, context=context))
        return doc

    def _number(self, doc: Document) -> None:
        key = (doc.issuer.cnpj, doc.model)
        self._counters[key] = self._counters.get(key, 0) + 1
        doc.number = self._counters[key]
        doc.numeric_code = self.rng.randrange(10**8)
        doc.access_key = build_access_key(
            uf_code=doc.issuer.location.uf_code,
            year=doc.issued_at.year,
            month=doc.issued_at.month,
            cnpj=doc.issuer.cnpj,
            model=doc.model,
            series=doc.series,
            number=doc.number,
            numeric_code=doc.numeric_code,
        )

    # ----- erros intencionais -------------------------------------------

    def _inject_error(self, doc: Document) -> None:
        mix = self.profile.errors.mix
        kinds = list(mix)
        kind: ErrorKind = _weighted(self.rng, kinds, [mix[k] for k in kinds])
        products = [i for i in doc.items if i.ncm]
        if kind == "invalid_ncm" and not products:
            kind = "divergent_rate"
        if kind == "missing_cbs_ibs":
            doc.has_tax_group = False
        elif kind == "divergent_rate":
            item = doc.items[0]
            item.apply_taxes(
                item.cbs_rate + self.tax.divergent_rate_delta,
                item.ibs_state_rate,
                item.ibs_city_rate,
            )
        elif kind == "invalid_ncm":
            products[0].ncm = self.rng.choice(["1905", "ABCD1234", "190590901"])
        elif kind == "inconsistent_total":
            doc.declared_total = doc.items_total + random_amount(
                self.rng, Decimal("1.00"), Decimal("50.00")
            )
        elif kind == "out_of_period":
            offset = -14 if self.rng.randrange(2) == 0 else self.months + 14
            target = self.start.plus(offset)
            doc.issued_at = doc.issued_at.replace(
                year=target.year, month=target.month, day=min(doc.issued_at.day, 28)
            )
        doc.injected_error = kind

    # ----- execução ------------------------------------------------------

    def run(self) -> CompanyDataset:
        p = self.profile
        company = self._company()
        loc = company.party.location
        all_regimes: list[Regime] = ["simples", "presumido", "real"]
        customers = [
            self.parties.make("Cliente", self.rng.choice(all_regimes), loc)
            for _ in range(p.sales.b2b_customers)
        ]
        segment_suppliers: list[tuple[SupplierSegment, list[Party]]] = [
            (
                seg,
                [
                    self.parties.make(seg.name, self.rng.choice(seg.regimes), loc)
                    for _ in range(seg.suppliers)
                ],
            )
            for seg in p.purchases.segments
        ]
        baseline = random_amount(self.rng, p.monthly_revenue.min, p.monthly_revenue.max)

        documents: list[Document] = []
        for offset in range(self.months):
            ym = self.start.plus(offset)
            revenue = baseline * p.seasonality[ym.month - 1] * random_factor(self.rng, "0.9", "1.1")
            month_docs: list[Document] = []

            n_sales = self.rng.randint(p.sales.docs_per_month.min, p.sales.docs_per_month.max)
            for _ in range(n_sales):
                recipient = (
                    self.rng.choice(customers) if _chance(self.rng, p.sales.b2b_share) else None
                )
                budget = revenue / n_sales * random_factor(self.rng, "0.5", "1.5")
                month_docs.append(
                    self._document(
                        ym=ym,
                        budget=budget,
                        catalog=p.sales.items,
                        code_prefix="P",
                        direction="outbound",
                        issuer=company.party,
                        recipient=recipient,
                    )
                )

            n_purchases = self.rng.randint(
                p.purchases.docs_per_month.min, p.purchases.docs_per_month.max
            )
            purchase_budget = revenue * p.purchases.ratio
            for _ in range(n_purchases):
                seg_idx, (segment, suppliers) = _weighted(
                    self.rng,
                    list(enumerate(segment_suppliers)),
                    [s.weight for s, _ in segment_suppliers],
                )
                budget = purchase_budget / n_purchases * random_factor(self.rng, "0.5", "1.5")
                month_docs.append(
                    self._document(
                        ym=ym,
                        budget=budget,
                        catalog=segment.items,
                        code_prefix=f"S{seg_idx}",
                        direction="inbound",
                        issuer=self.rng.choice(suppliers),
                        recipient=company.party,
                    )
                )

            month_docs.sort(key=lambda d: (d.issued_at, d.direction, d.issuer.cnpj))
            for doc in month_docs:
                self._number(doc)
                if _chance(self.rng, self.error_rate):
                    self._inject_error(doc)
            documents.extend(month_docs)

        return CompanyDataset(
            company=company,
            customers=customers,
            suppliers=[s for _, group in segment_suppliers for s in group],
            documents=documents,
            start=self.start,
            months=self.months,
        )


def generate_company(
    profile_name: str,
    *,
    seed: int,
    start: YearMonth,
    months: int,
    error_rate: Decimal | None = None,
) -> CompanyDataset:
    rng = random.Random(seed)
    return CompanyGenerator(
        load_profile(profile_name), rng, start, months, error_rate=error_rate
    ).run()


def generate_portfolio(
    companies: int,
    *,
    seed: int,
    start: YearMonth,
    months: int,
    profiles: Sequence[str],
    error_rate: Decimal | None = None,
) -> Portfolio:
    """Gera um escritório fictício com N empresas, distribuídas em rodízio entre os perfis."""
    if companies < 1 or not profiles:
        raise ValueError("informe ao menos uma empresa e um perfil")
    rng = random.Random(seed)
    used: set[str] = set()
    names = load_names()
    firm_factory = _PartyFactory(rng, names, used)
    firm = firm_factory.make(rng.choice(names.firm_words), "presumido", load_locations()["SP"])
    order = list(profiles)
    rng.shuffle(order)
    portfolio = Portfolio(firm=firm)
    for index in range(companies):
        company_rng = random.Random(rng.getrandbits(64))
        profile = load_profile(order[index % len(order)])
        portfolio.datasets.append(
            CompanyGenerator(
                profile, company_rng, start, months, error_rate=error_rate, used_cnpjs=used
            ).run()
        )
    return portfolio


def expected_validation(kind: ErrorKind | None) -> str | None:
    return EXPECTED_VALIDATION[kind] if kind else None
