"""NFS-e simplificada (layout próprio do projeto, modelo 99; ver docs/rules/synthetic-layouts.md).

O layout nacional da NFS-e fica para a fase 2.
"""

from decimal import Decimal

from lxml import etree

from app.core.br_ids import normalize_cnpj
from app.modules.ingestion.mappings import (
    CRT_REGIME,
    LayoutError,
    ParsedDocument,
    ParsedItem,
    Reader,
    parse_issue_date,
    required,
    required_decimal,
)

NS = "urn:copiloto-tributario:nfse-simplificada:v1"
MAPPING_VERSION = "nfse-simplificada-1.0@1"

r = Reader(NS)


def _item(el: etree._Element, index: int) -> ParsedItem:
    number_raw = el.get("nItem")
    gross = r.decimal(el, "vServ")
    quantity = r.decimal(el, "qCom")
    unit_price = r.decimal(el, "vUnit")
    item = ParsedItem(
        item_number=int(number_raw) if number_raw and number_raw.isdigit() else index,
        description=r.text(el, "xServ") or "(sem descrição)",
        quantity=quantity if quantity is not None else Decimal(1),
        unit_price=unit_price if unit_price is not None else (gross or Decimal(0)),
        gross_amount=gross if gross is not None else Decimal(0),
        discount_amount=r.decimal(el, "vDesc") or Decimal(0),
        nbs=r.text(el, "NBS"),
    )
    g = r.find(el, "IBSCBS")
    if g is not None:
        item.cst_ibs_cbs = r.text(g, "CST")
        item.c_class_trib = r.text(g, "cClassTrib")
        item.cbs_base = item.ibs_base = r.decimal(g, "vBC")
        item.reduction_pct = r.decimal(g, "pRedAliq")
        item.ibs_state_rate = r.decimal(g, "pIBSUF")
        item.ibs_city_rate = r.decimal(g, "pIBSMun")
        state, city = r.decimal(g, "vIBSUF"), r.decimal(g, "vIBSMun")
        item.ibs_amount = state + city if state is not None and city is not None else None
        item.cbs_rate = r.decimal(g, "pCBS")
        item.cbs_amount = r.decimal(g, "vCBS")
    return item


def parse(root: etree._Element) -> ParsedDocument:
    inf = r.find(root, "infNFSe")
    if inf is None:
        raise LayoutError("layout_unsupported", "grupo infNFSe não encontrado")
    prest = r.find(inf, "prestador")
    tom = r.find(inf, "tomador")
    tom_cnpj = r.text(tom, "CNPJ")
    totals = r.find(inf, "totais")
    services = r.findall(inf, "servicos/servico")
    items = [_item(el, i) for i, el in enumerate(services, start=1)]
    return ParsedDocument(
        access_key=required(r.text(inf, "chave"), "chave de acesso"),
        doc_type="nfse",
        layout="nfse",
        parse_version=MAPPING_VERSION,
        issue_date=parse_issue_date(r.text(inf, "dhEmi")),
        issuer_cnpj=normalize_cnpj(required(r.text(prest, "CNPJ"), "CNPJ do prestador")),
        issuer_name=r.text(prest, "xNome"),
        issuer_regime=CRT_REGIME.get(r.text(prest, "CRT") or ""),
        issuer_state=r.text(prest, "UF"),
        recipient_cnpj=normalize_cnpj(tom_cnpj) if tom_cnpj else None,
        recipient_name=r.text(tom, "xNome"),
        total_amount=required_decimal(r.decimal(totals, "vLiq"), "total da nota (vLiq)"),
        has_tax_group=any(r.find(el, "IBSCBS") is not None for el in services),
        cbs_amount=r.decimal(totals, "vCBS"),
        ibs_state_amount=r.decimal(totals, "vIBSUF"),
        ibs_city_amount=r.decimal(totals, "vIBSMun"),
        items=items,
    )
