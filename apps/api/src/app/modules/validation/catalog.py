"""Catálogo de validações de notas (SPEC §11).

Cada regra é uma classe registrada com `@register`, com código, severidade e mensagem em
português. Regras `fatal` (VAL-001, VAL-002) rodam antes da persistência: a nota não é gravada
e a inconsistência fica ligada só à empresa.

Notas de implementação:
- VAL-004/VAL-005 recalculam o item com o tax-engine (nunca aqui) na data de emissão. Sem regra
  vigente para a data, o item não é avaliado. VAL-005 só é emitida quando a alíquota confere,
  pois uma alíquota divergente (VAL-004) já explica o valor divergente.
- VAL-010 tem duas partes: data futura (aqui, por nota) e nota fora da janela analisada (no fim
  do lote, comparando com a mediana das datas do lote; ver `out_of_window`).
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, ClassVar, Literal

from pydantic import ValidationError

from app.core.br_ids import is_valid_access_key, is_valid_cnpj
from app.modules.ingestion.mappings import ParsedDocument, ParsedItem
from tax_engine import Engine, ItemTaxResult, OperationItem, TaxContext, TaxEngineError

Severity = Literal["info", "warning", "error"]
HUNDRED = Decimal(100)
NCM_RE = re.compile(r"^\d{8}$")
MODEL_BY_DOC_TYPE = {"nfe": "55", "nfce": "65", "nfse": "99"}
BRT = timezone(timedelta(hours=-3))


def today_br() -> date:
    return datetime.now(BRT).date()


@dataclass(frozen=True)
class IssueDraft:
    code: str
    severity: Severity
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    item_number: int | None = None


@dataclass
class DocumentContext:
    doc: ParsedDocument
    direction: str | None
    engine: Engine | None
    today: date
    mandatory_from: date
    tolerance: Decimal
    _expected: dict[int, ItemTaxResult | None] = field(default_factory=dict)

    def expected(self, item: ParsedItem) -> ItemTaxResult | None:
        """Tributos do item recalculados pelo motor (None se não for possível)."""
        if item.item_number in self._expected:
            return self._expected[item.item_number]
        result: ItemTaxResult | None = None
        if self.engine is not None:
            context = TaxContext(
                regime="simples" if self.doc.issuer_regime == "simples" else None,
                state=self.doc.issuer_state,
            )
            try:
                operation = OperationItem(
                    description=item.description,
                    ncm=item.ncm,
                    nbs=item.nbs,
                    c_class_trib=item.c_class_trib,
                    gross_amount=item.gross_amount,
                    discount_amount=item.discount_amount,
                )
                result = self.engine.calculate_item(operation, self.doc.issue_date, context=context)
            except (TaxEngineError, ValidationError):
                result = None
        self._expected[item.item_number] = result
        return result


class ValidationRule(ABC):
    code: ClassVar[str]
    severity: ClassVar[Severity]
    title: ClassVar[str]
    fatal: ClassVar[bool] = False

    def issue(self, message: str, *, item: ParsedItem | None = None, **details: Any) -> IssueDraft:
        return IssueDraft(
            code=self.code,
            severity=self.severity,
            message=message,
            details={k: _jsonable(v) for k, v in details.items()},
            item_number=item.item_number if item else None,
        )

    @abstractmethod
    def check(self, ctx: DocumentContext) -> Iterable[IssueDraft]: ...


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


CATALOG: list[ValidationRule] = []


def register[R: type[ValidationRule]](cls: R) -> R:
    CATALOG.append(cls())
    return cls


def catalog_info() -> list[dict[str, str]]:
    return [{"code": r.code, "severity": r.severity, "title": r.title} for r in CATALOG]


def _pct(value: Decimal) -> Decimal:
    return (value * HUNDRED).quantize(Decimal("0.0001"))


# ----- regras -----------------------------------------------------------------


@register
class InvalidAccessKey(ValidationRule):
    code, severity, fatal = "VAL-001", "error", True
    title = "Chave de acesso inválida"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        key, doc = ctx.doc.access_key, ctx.doc
        if not is_valid_access_key(key):
            yield self.issue(
                "Chave de acesso inválida (formato ou dígito verificador).", access_key=key
            )
        elif key[6:20] != doc.issuer_cnpj or key[20:22] != MODEL_BY_DOC_TYPE[doc.doc_type]:
            yield self.issue(
                "Chave de acesso não corresponde ao emitente ou ao modelo do documento.",
                access_key=key,
            )


@register
class InvalidCnpj(ValidationRule):
    code, severity, fatal = "VAL-002", "error", True
    title = "CNPJ do emitente ou destinatário inválido"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        doc = ctx.doc
        if not is_valid_cnpj(doc.issuer_cnpj):
            yield self.issue(
                "CNPJ do emitente inválido.", access_key=doc.access_key, cnpj=doc.issuer_cnpj
            )
        if doc.recipient_cnpj and not is_valid_cnpj(doc.recipient_cnpj):
            yield self.issue(
                "CNPJ do destinatário inválido.",
                access_key=doc.access_key,
                cnpj=doc.recipient_cnpj,
            )


@register
class MissingTaxGroup(ValidationRule):
    code, severity = "VAL-003", "warning"
    title = "Grupo CBS/IBS ausente"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        if not ctx.doc.has_tax_group and ctx.doc.issue_date >= ctx.mandatory_from:
            yield self.issue(
                "Nota sem o grupo de CBS/IBS, emitida a partir da data de obrigatoriedade "
                f"({ctx.mandatory_from:%d/%m/%Y}).",
                mandatory_from=ctx.mandatory_from,
            )


@register
class DivergentCbsRate(ValidationRule):
    code, severity = "VAL-004", "warning"
    title = "Alíquota de CBS divergente da esperada"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        for item in ctx.doc.items:
            expected = ctx.expected(item) if item.cbs_rate is not None else None
            if expected is None or item.cbs_rate is None:
                continue
            expected_pct = _pct(expected.cbs_rate)
            if item.cbs_rate.quantize(Decimal("0.0001")) != expected_pct:
                yield self.issue(
                    f"Item {item.item_number}: alíquota de CBS destacada {item.cbs_rate}% "
                    f"difere da esperada {expected_pct}% (regras {expected.rule_set_version}).",
                    item=item,
                    highlighted_pct=item.cbs_rate,
                    expected_pct=expected_pct,
                    rule_set_version=expected.rule_set_version,
                )


@register
class DivergentTaxAmount(ValidationRule):
    code, severity = "VAL-005", "warning"
    title = "Valor de CBS/IBS divergente do recalculado"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        for item in ctx.doc.items:
            expected = ctx.expected(item) if item.cbs_rate is not None else None
            if expected is None or item.cbs_rate is None:
                continue
            if item.cbs_rate.quantize(Decimal("0.0001")) != _pct(expected.cbs_rate):
                continue  # explicado pela VAL-004
            for label, found, calc in (
                ("CBS", item.cbs_amount, expected.cbs_amount),
                ("IBS", item.ibs_amount, expected.ibs_amount),
            ):
                if found is not None and abs(found - calc) > ctx.tolerance:
                    yield self.issue(
                        f"Item {item.item_number}: {label} destacado R$ {found} difere do "
                        f"recalculado R$ {calc}.",
                        item=item,
                        tax=label,
                        highlighted=found,
                        recalculated=calc,
                        tolerance=ctx.tolerance,
                    )


@register
class InvalidNcm(ValidationRule):
    code, severity = "VAL-006", "warning"
    title = "NCM ausente ou inválido"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        if ctx.doc.layout != "nfe":
            return  # NFS-e usa NBS
        for item in ctx.doc.items:
            if item.ncm is None:
                yield self.issue(f"Item {item.item_number}: NCM ausente.", item=item)
            elif not NCM_RE.match(item.ncm):
                yield self.issue(
                    f"Item {item.item_number}: NCM com formato inválido ({item.ncm}); "
                    "o NCM tem 8 dígitos.",
                    item=item,
                    ncm=item.ncm,
                )


@register
class MissingClassTrib(ValidationRule):
    code, severity = "VAL-007", "info"
    title = "cClassTrib ausente"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        if not ctx.doc.has_tax_group:
            return  # já coberto pela VAL-003
        for item in ctx.doc.items:
            if item.c_class_trib is None:
                yield self.issue(
                    f"Item {item.item_number}: código de classificação tributária "
                    "(cClassTrib) ausente.",
                    item=item,
                )


@register
class InconsistentTotal(ValidationRule):
    code, severity = "VAL-008", "warning"
    title = "Soma dos itens diverge do total"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        items_total = sum((i.net_amount for i in ctx.doc.items), Decimal(0))
        if abs(items_total - ctx.doc.total_amount) > ctx.tolerance:
            yield self.issue(
                f"Soma dos itens (R$ {items_total}) difere do total da nota "
                f"(R$ {ctx.doc.total_amount}).",
                items_total=items_total,
                document_total=ctx.doc.total_amount,
            )


@register
class SimplesSupplier(ValidationRule):
    code, severity = "VAL-009", "info"
    title = "Fornecedor do Simples"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        if ctx.direction == "inbound" and ctx.doc.issuer_regime == "simples":
            yield self.issue(
                "Fornecedor do Simples Nacional: o crédito de CBS/IBS nesta compra pode ser "
                "menor. Vale analisar este fornecedor.",
                supplier_cnpj=ctx.doc.issuer_cnpj,
            )


@register
class OutOfPeriod(ValidationRule):
    code, severity = "VAL-010", "warning"
    title = "Data futura ou fora do período analisado"

    def check(self, ctx: DocumentContext) -> Iterator[IssueDraft]:
        if ctx.doc.issue_date > ctx.today:
            yield self.issue(
                f"Nota com data de emissão futura ({ctx.doc.issue_date:%d/%m/%Y}).",
                issue_date=ctx.doc.issue_date,
                reason="future",
            )

    @classmethod
    def out_of_window(cls, issue_date: date, reference: date, window_months: int) -> bool:
        distance = abs(
            (issue_date.year * 12 + issue_date.month) - (reference.year * 12 + reference.month)
        )
        return distance > window_months

    def window_issue(self, issue_date: date, reference: date, window_months: int) -> IssueDraft:
        return self.issue(
            f"Nota de {issue_date:%m/%Y} está fora do período analisado (mais de "
            f"{window_months} meses da referência {reference:%m/%Y}).",
            issue_date=issue_date,
            reference=reference,
            reason="out_of_window",
        )


def rule(code: str) -> ValidationRule:
    return next(r for r in CATALOG if r.code == code)


def run(ctx: DocumentContext, *, fatal: bool) -> list[IssueDraft]:
    return [issue for r in CATALOG if r.fatal == fatal for issue in r.check(ctx)]
