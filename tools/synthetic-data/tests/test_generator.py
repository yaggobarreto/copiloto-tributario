import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree

from synthetic_data.cli import main
from synthetic_data.config import available_profiles, load_profile
from synthetic_data.generator import YearMonth, generate_company, generate_portfolio
from synthetic_data.identifiers import is_valid_access_key, is_valid_cnpj
from synthetic_data.output import render_document
from tax_engine import Engine, OperationItem, RuleSet

NFE_NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
START = YearMonth(2027, 1)
SAFE_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _tree_digest(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_all_profiles_load() -> None:
    names = available_profiles()
    assert set(names) >= {
        "padaria",
        "oficina_mecanica",
        "clinica_odontologica",
        "distribuidora",
        "software_house",
    }
    for name in names:
        assert load_profile(name).name == name


def test_unknown_profile() -> None:
    with pytest.raises(ValueError, match="perfil desconhecido"):
        load_profile("inexistente")


def test_year_month() -> None:
    assert YearMonth.parse("2027-11").plus(3) == YearMonth(2028, 2)
    assert YearMonth(2028, 2).days == 29
    assert str(YearMonth(2027, 1).plus(-1)) == "2026-12"
    with pytest.raises(ValueError, match="mês inválido"):
        YearMonth.parse("2027-13")


def test_same_seed_same_files(tmp_path: Path) -> None:
    for run in ("a", "b"):
        assert (
            main(
                [
                    "generate",
                    "--profile",
                    "padaria",
                    "--months",
                    "2",
                    "--seed",
                    "42",
                    "--out",
                    str(tmp_path / run),
                ]
            )
            == 0
        )
    digest_a, digest_b = _tree_digest(tmp_path / "a"), _tree_digest(tmp_path / "b")
    assert digest_a
    assert digest_a == digest_b


def test_different_seed_different_data() -> None:
    a = generate_company("padaria", seed=1, start=START, months=1)
    b = generate_company("padaria", seed=2, start=START, months=1)
    assert a.company.party.cnpj != b.company.party.cnpj


def test_out_dir_must_be_empty(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("x")
    with pytest.raises(SystemExit):
        main(["generate", "--profile", "padaria", "--seed", "1", "--out", str(tmp_path)])


def test_portfolio_identifiers_valid_and_unique() -> None:
    portfolio = generate_portfolio(10, seed=7, start=START, months=2, profiles=available_profiles())
    cnpjs = [portfolio.firm.cnpj]
    keys: list[str] = []
    for ds in portfolio.datasets:
        cnpjs.append(ds.company.party.cnpj)
        cnpjs += [p.cnpj for p in ds.customers + ds.suppliers]
        keys += [d.access_key for d in ds.documents]
    assert all(is_valid_cnpj(c) for c in cnpjs)
    assert all(is_valid_access_key(k) for k in keys)
    assert len(set(cnpjs)) == len(cnpjs)
    assert len(set(keys)) == len(keys)
    assert {ds.company.profile for ds in portfolio.datasets} == set(available_profiles())


@pytest.mark.parametrize("profile", available_profiles())
def test_documents_are_consistent(profile: str) -> None:
    ds = generate_company(profile, seed=3, start=START, months=2, error_rate=Decimal(0))
    company = ds.company.party.cnpj
    assert ds.documents
    for doc in ds.documents:
        assert doc.injected_error is None
        assert doc.total == doc.items_total > 0
        if doc.direction == "outbound":
            assert doc.issuer.cnpj == company
        else:
            assert doc.recipient is not None
            assert doc.recipient.cnpj == company
        for item in doc.items:
            assert item.cbs_amount >= 0
            assert item.base > 0
            if item.kind == "product":
                assert item.ncm is not None
                assert len(item.ncm) == 8


def test_sales_follow_seasonality_and_dates() -> None:
    ds = generate_company("distribuidora", seed=11, start=START, months=3, error_rate=Decimal(0))
    for doc in ds.documents:
        assert (doc.issued_at.year, doc.issued_at.month) == (doc.period.year, doc.period.month)
        assert doc.access_key[2:6] == doc.issued_at.strftime("%y%m")


def test_nfe_xml_is_well_formed_and_carries_values() -> None:
    ds = generate_company("distribuidora", seed=5, start=START, months=1, error_rate=Decimal(0))
    doc = next(d for d in ds.documents if d.doc_type == "nfe")
    root = etree.fromstring(render_document(doc).encode(), SAFE_PARSER)
    assert root.findtext(".//n:infProt/n:chNFe", namespaces=NFE_NS) == doc.access_key
    assert root.findtext(".//n:emit/n:CNPJ", namespaces=NFE_NS) == doc.issuer.cnpj
    assert root.findtext(".//n:ide/n:tpAmb", namespaces=NFE_NS) == "2"
    v_cbs = root.findtext(".//n:IBSCBSTot/n:gCBS/n:vCBS", namespaces=NFE_NS)
    assert Decimal(v_cbs or "x") == doc.cbs_total
    p_cbs = root.findtext(".//n:det/n:imposto/n:IBSCBS/n:gIBSCBS/n:gCBS/n:pCBS", namespaces=NFE_NS)
    assert Decimal(p_cbs or "x") == doc.items[0].cbs_rate * 100


def test_nfse_xml_is_well_formed() -> None:
    ds = generate_company("software_house", seed=5, start=START, months=1, error_rate=Decimal(0))
    doc = ds.documents[0]
    assert doc.doc_type == "nfse"
    root = etree.fromstring(render_document(doc).encode(), SAFE_PARSER)
    assert root.tag.endswith("NFSeSimplificada")


def test_reduced_rate_items_show_reduction() -> None:
    ds = generate_company(
        "clinica_odontologica", seed=8, start=START, months=1, error_rate=Decimal(0)
    )
    reduced = [i for d in ds.documents for i in d.items if i.c_class_trib == "200000"]
    assert reduced
    for item in reduced:
        assert item.reduction > 0
        assert item.cst == "200"


def test_error_injection_matches_manifest(tmp_path: Path) -> None:
    out = tmp_path / "erros"
    assert (
        main(
            [
                "generate",
                "--profile",
                "oficina_mecanica",
                "--months",
                "3",
                "--seed",
                "9",
                "--error-rate",
                "1",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    docs = manifest["documents"]
    assert docs
    assert all(d["injected_error"] for d in docs)
    expected = {"VAL-003", "VAL-004", "VAL-006", "VAL-008", "VAL-010"}
    assert {d["expected_validation"] for d in docs} == expected

    for entry in docs:
        root = etree.fromstring((out / entry["path"]).read_bytes(), SAFE_PARSER)
        text = etree.tostring(root, encoding="unicode")
        kind = entry["injected_error"]
        if kind == "missing_cbs_ibs":
            assert "IBSCBS" not in text
        elif kind == "inconsistent_total" and entry["doc_type"] != "nfse":
            v_prod = Decimal(root.findtext(".//n:ICMSTot/n:vProd", namespaces=NFE_NS) or "0")
            v_desc = Decimal(root.findtext(".//n:ICMSTot/n:vDesc", namespaces=NFE_NS) or "0")
            v_nf = Decimal(root.findtext(".//n:ICMSTot/n:vNF", namespaces=NFE_NS) or "0")
            assert v_nf != v_prod - v_desc
        elif kind == "out_of_period":
            dh = root.findtext(".//{*}dhEmi") or ""
            assert not ("2027-01" <= dh[:7] <= "2027-03")


def test_highlighted_taxes_match_engine() -> None:
    """Notas sem erro intencional destacam exatamente o que o tax-engine calcula."""
    engine = Engine(RuleSet.from_seed("example_2027"))
    ds = generate_company(
        "clinica_odontologica", seed=21, start=START, months=1, error_rate=Decimal(0)
    )
    for doc in ds.documents:
        for item in doc.items:
            expected = engine.calculate_item(
                OperationItem(
                    ncm=item.ncm,
                    nbs=item.nbs,
                    c_class_trib=item.c_class_trib,
                    gross_amount=item.gross,
                    discount_amount=item.discount,
                ),
                doc.issued_at.date(),
            )
            assert item.cbs_amount == expected.cbs_amount
            assert item.ibs_amount == expected.ibs_amount
