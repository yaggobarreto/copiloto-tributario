"""Renderização dos XMLs e gravação determinística em disco.

Layout de saída:
    <out>/manifest.json
    <out>/firm.json                                  (apenas carteira)
    <out>/<cnpj>/company.json
    <out>/<cnpj>/xml/<yyyy>/<mm>/<chave>.xml         (mês de geração da nota)
"""

import json
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, PackageLoader

from synthetic_data.generator import (
    GENERATOR_VERSION,
    CompanyDataset,
    Document,
    Party,
    Portfolio,
    expected_validation,
)
from synthetic_data.money import fmt

_env = Environment(
    loader=PackageLoader("synthetic_data", "templates"),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)
_env.filters["money"] = lambda v: fmt(v, 2)
_env.filters["qty"] = lambda v: fmt(v, 4)
_env.filters["pct"] = lambda v: fmt(v * 100, 4)


def render_document(doc: Document) -> str:
    template = _env.get_template("nfse.xml.j2" if doc.doc_type == "nfse" else "nfe.xml.j2")
    return template.render(d=doc, generator_version=GENERATOR_VERSION)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


def _json(data: object) -> str:
    def default(value: object) -> str:
        if isinstance(value, Decimal):
            return str(value)
        raise TypeError(f"tipo não serializável: {type(value).__name__}")

    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, default=default) + "\n"


def _party_dict(p: Party) -> dict[str, object]:
    return {
        "cnpj": p.cnpj,
        "legal_name": p.legal_name,
        "regime": p.regime,
        "state": p.location.state,
        "is_synthetic": True,
    }


def _write_dataset(out: Path, ds: CompanyDataset) -> list[dict[str, object]]:
    cnpj = ds.company.party.cnpj
    base = out / cnpj
    _write_text(
        base / "company.json",
        _json(
            {
                "company": ds.company.to_dict(),
                "customers": [_party_dict(c) for c in ds.customers],
                "suppliers": [_party_dict(s) for s in ds.suppliers],
            }
        ),
    )
    entries: list[dict[str, object]] = []
    for doc in ds.documents:
        rel = Path(
            cnpj,
            "xml",
            f"{doc.period.year:04d}",
            f"{doc.period.month:02d}",
            f"{doc.access_key}.xml",
        )
        _write_text(out / rel, render_document(doc))
        entries.append(
            {
                "access_key": doc.access_key,
                "company_cnpj": cnpj,
                "doc_type": doc.doc_type,
                "direction": doc.direction,
                "period": str(doc.period),
                "path": rel.as_posix(),
                "total": doc.total,
                "injected_error": doc.injected_error,
                "expected_validation": expected_validation(doc.injected_error),
            }
        )
    return entries


def _summary(entries: Iterable[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for e in entries:
        key = str(e["injected_error"] or "none")
        counts[key] = counts.get(key, 0) + 1
    return counts


def write_outputs(
    out: Path,
    datasets: list[CompanyDataset],
    *,
    params: dict[str, object],
    firm: Party | None = None,
) -> dict[str, object]:
    out.mkdir(parents=True, exist_ok=True)
    documents: list[dict[str, object]] = []
    companies: list[dict[str, object]] = []
    for ds in datasets:
        entries = _write_dataset(out, ds)
        documents.extend(entries)
        companies.append(
            {
                "cnpj": ds.company.party.cnpj,
                "profile": ds.company.profile,
                "documents": len(entries),
            }
        )
    if firm is not None:
        _write_text(out / "firm.json", _json({"firm": _party_dict(firm), "plan": "demo"}))
    manifest: dict[str, object] = {
        "generator_version": GENERATOR_VERSION,
        "synthetic": True,
        "params": params,
        "companies": companies,
        "documents": documents,
        "errors_summary": _summary(documents),
    }
    _write_text(out / "manifest.json", _json(manifest))
    return manifest


def write_portfolio(
    out: Path, portfolio: Portfolio, params: dict[str, object]
) -> dict[str, object]:
    return write_outputs(out, portfolio.datasets, params=params, firm=portfolio.firm)
