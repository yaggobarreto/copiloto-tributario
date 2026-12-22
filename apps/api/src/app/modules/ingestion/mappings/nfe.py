"""NF-e (55) e NFC-e (65), layout 4.00 com o grupo IBSCBS da NT 2025.002-RTC.

Estrutura usada (ver docs/rules/synthetic-layouts.md):
    det/imposto/IBSCBS: CST, cClassTrib, gIBSCBS{vBC, gIBSUF{pIBSUF, gRed?, vIBSUF},
        gIBSMun{pIBSMun, gRed?, vIBSMun}, vIBS, gCBS{pCBS, gRed?, vCBS}}
    total/IBSCBSTot: vBCIBSCBS, gIBS{gIBSUF{vIBSUF}, gIBSMun{vIBSMun}, vIBS}, gCBS{vCBS}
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

NS = "http://www.portalfiscal.inf.br/nfe"
MAPPING_VERSION = "nfe-4.00/rtc-nt2025.002@1"
DOC_TYPE_BY_MODEL = {"55": "nfe", "65": "nfce"}

r = Reader(NS)


def _item(det: etree._Element, index: int) -> ParsedItem:
    prod = r.find(det, "prod")
    number_raw = det.get("nItem")
    number = int(number_raw) if number_raw and number_raw.isdigit() else index
    gross = r.decimal(prod, "vProd")
    quantity = r.decimal(prod, "qCom")
    unit_price = r.decimal(prod, "vUnCom")
    item = ParsedItem(
        item_number=number,
        description=r.text(prod, "xProd") or "(sem descrição)",
        quantity=quantity if quantity is not None else Decimal(1),
        unit_price=unit_price if unit_price is not None else (gross or Decimal(0)),
        gross_amount=gross if gross is not None else Decimal(0),
        discount_amount=r.decimal(prod, "vDesc") or Decimal(0),
        ncm=r.text(prod, "NCM"),
        cfop=r.text(prod, "CFOP"),
        has_product_code=prod is not None,
    )
    group = r.find(det, "imposto/IBSCBS")
    if group is not None:
        item.cst_ibs_cbs = r.text(group, "CST")
        item.c_class_trib = r.text(group, "cClassTrib")
        g = r.find(group, "gIBSCBS")
        base = r.decimal(g, "vBC")
        item.cbs_base = item.ibs_base = base
        item.ibs_state_rate = r.decimal(g, "gIBSUF/pIBSUF")
        item.ibs_city_rate = r.decimal(g, "gIBSMun/pIBSMun")
        item.ibs_amount = r.decimal(g, "vIBS")
        item.cbs_rate = r.decimal(g, "gCBS/pCBS")
        item.cbs_amount = r.decimal(g, "gCBS/vCBS")
        item.reduction_pct = r.decimal(g, "gCBS/gRed/pRedAliq")
    return item


def parse(root: etree._Element) -> ParsedDocument:
    inf = r.find(root, "NFe/infNFe") if etree.QName(root).localname == "nfeProc" else None
    if inf is None:
        inf = r.find(root, "infNFe")
    if inf is None:
        raise LayoutError("layout_unsupported", "grupo infNFe não encontrado")
    key = (inf.get("Id") or "").removeprefix("NFe") or r.text(root, "protNFe/infProt/chNFe")
    ide = r.find(inf, "ide")
    model = r.text(ide, "mod") or ""
    doc_type = DOC_TYPE_BY_MODEL.get(model)
    if doc_type is None:
        raise LayoutError("layout_unsupported", f"modelo de documento não suportado: {model!r}")
    emit = r.find(inf, "emit")
    dest = r.find(inf, "dest")
    dest_cnpj = r.text(dest, "CNPJ")
    totals = r.find(inf, "total")
    tax_tot = r.find(totals, "IBSCBSTot") if totals is not None else None
    items = [_item(det, i) for i, det in enumerate(r.findall(inf, "det"), start=1)]
    return ParsedDocument(
        access_key=required(key, "chave de acesso"),
        doc_type=doc_type,
        layout="nfe",
        parse_version=MAPPING_VERSION,
        issue_date=parse_issue_date(r.text(ide, "dhEmi") or r.text(ide, "dEmi")),
        issuer_cnpj=normalize_cnpj(required(r.text(emit, "CNPJ"), "CNPJ do emitente")),
        issuer_name=r.text(emit, "xNome"),
        issuer_regime=CRT_REGIME.get(r.text(emit, "CRT") or ""),
        issuer_state=r.text(emit, "enderEmit/UF"),
        recipient_cnpj=normalize_cnpj(dest_cnpj) if dest_cnpj else None,
        recipient_name=r.text(dest, "xNome"),
        total_amount=required_decimal(r.decimal(totals, "ICMSTot/vNF"), "total da nota (vNF)"),
        has_tax_group=any(
            r.find(det, "imposto/IBSCBS") is not None for det in r.findall(inf, "det")
        ),
        cbs_amount=r.decimal(tax_tot, "gCBS/vCBS"),
        ibs_state_amount=r.decimal(tax_tot, "gIBS/gIBSUF/vIBSUF"),
        ibs_city_amount=r.decimal(tax_tot, "gIBS/gIBSMun/vIBSMun"),
        items=items,
    )
