"""Mapeamento XML → modelo interno, um módulo por layout (SPEC §9.2).

Percentuais ficam como no XML, em pontos percentuais (8.8000 = 8,8%), igual às colunas
`*_rate` do banco. Campos ausentes viram None e são tratados pelas validações; só a falta de
chave de acesso, CNPJ do emitente ou total é fatal.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from lxml import etree

from app.modules.ingestion.safe_io import UnsafeInputError


class LayoutError(UnsafeInputError):
    pass


@dataclass
class ParsedItem:
    item_number: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal = Decimal(0)
    ncm: str | None = None
    nbs: str | None = None
    cfop: str | None = None
    c_class_trib: str | None = None
    cst_ibs_cbs: str | None = None
    cbs_base: Decimal | None = None
    cbs_rate: Decimal | None = None
    cbs_amount: Decimal | None = None
    ibs_base: Decimal | None = None
    ibs_state_rate: Decimal | None = None
    ibs_city_rate: Decimal | None = None
    ibs_amount: Decimal | None = None
    reduction_pct: Decimal | None = None
    has_product_code: bool = False

    @property
    def net_amount(self) -> Decimal:
        return self.gross_amount - self.discount_amount


@dataclass
class ParsedDocument:
    access_key: str
    doc_type: str
    layout: str
    parse_version: str
    issue_date: date
    issuer_cnpj: str
    issuer_name: str | None
    issuer_regime: str | None
    issuer_state: str | None
    recipient_cnpj: str | None
    recipient_name: str | None
    total_amount: Decimal
    has_tax_group: bool
    cbs_amount: Decimal | None = None
    ibs_state_amount: Decimal | None = None
    ibs_city_amount: Decimal | None = None
    items: list[ParsedItem] = field(default_factory=list)


# CRT: 1 = Simples Nacional, 2 = Simples com excesso de sublimite, 3 = regime normal, 4 = MEI.
CRT_REGIME = {"1": "simples", "2": "simples", "3": "normal", "4": "simples"}


class Reader:
    """Acesso a tags com namespace padrão, devolvendo texto limpo ou None."""

    def __init__(self, ns: str) -> None:
        self.ns = ns

    def _path(self, path: str) -> str:
        return "/".join(f"{{{self.ns}}}{p}" for p in path.split("/"))

    def find(self, el: etree._Element, path: str) -> etree._Element | None:
        return el.find(self._path(path))

    def findall(self, el: etree._Element, path: str) -> list[etree._Element]:
        return list(el.findall(self._path(path)))

    def text(self, el: etree._Element | None, path: str) -> str | None:
        if el is None:
            return None
        node = el.find(self._path(path))
        if node is None or node.text is None:
            return None
        value = node.text.strip()
        return value or None

    def decimal(self, el: etree._Element | None, path: str) -> Decimal | None:
        raw = self.text(el, path)
        if raw is None:
            return None
        try:
            value = Decimal(raw)
        except InvalidOperation:
            return None
        return value if value.is_finite() else None


def parse_issue_date(raw: str | None) -> date:
    if not raw or len(raw) < 10:
        raise LayoutError("missing_field", "data de emissão ausente")
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise LayoutError("invalid_field", f"data de emissão inválida: {raw[:25]}") from exc


def required(value: str | None, what: str) -> str:
    if not value:
        raise LayoutError("missing_field", f"{what} ausente")
    return value


def required_decimal(value: Decimal | None, what: str) -> Decimal:
    if value is None:
        raise LayoutError("missing_field", f"{what} ausente ou inválido")
    return value


def parse_document(root: etree._Element) -> ParsedDocument:
    from app.modules.ingestion.mappings import nfe, nfse

    tag = etree.QName(root)
    if tag.namespace == nfe.NS and tag.localname in ("nfeProc", "NFe"):
        return nfe.parse(root)
    if tag.namespace == nfse.NS and tag.localname == "NFSeSimplificada":
        return nfse.parse(root)
    raise LayoutError(
        "layout_unsupported",
        f"layout não suportado: {tag.localname} ({tag.namespace or 'sem namespace'})",
    )
