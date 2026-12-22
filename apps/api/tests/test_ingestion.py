"""Ingestão de notas sintéticas e catálogo de validações (Etapa 4)."""

import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from synthetic_data.generator import CompanyDataset, YearMonth, generate_company
from synthetic_data.identifiers import access_key_check_digit
from synthetic_data.output import render_document
from tests_api_helpers import World, login, make_zip, upload

pytestmark = pytest.mark.db
# Período no passado: VAL-010 sinaliza datas futuras em relação a hoje.
START = YearMonth(2026, 1)


def _dataset(profile: str, seed: int = 3, error_rate: str = "0.30") -> CompanyDataset:
    return generate_company(
        profile, seed=seed, start=START, months=3, error_rate=Decimal(error_rate)
    )


def _insert_company(s: Session, firm_id: uuid.UUID, ds: CompanyDataset) -> uuid.UUID:
    c = ds.company.to_dict()
    with s.begin():
        return uuid.UUID(
            str(
                s.execute(
                    text(
                        "INSERT INTO company (firm_id, cnpj, legal_name, trade_name, state, "
                        "city_ibge_code, tax_regime, cbs_ibs_option, sector_profile, "
                        "is_synthetic) VALUES (:f, :cnpj, :ln, :tn, :st, :city, :reg, :opt, "
                        ":sec, true) RETURNING id"
                    ),
                    {
                        "f": firm_id,
                        "cnpj": c["cnpj"],
                        "ln": c["legal_name"],
                        "tn": c["trade_name"],
                        "st": c["state"],
                        "city": c["city_ibge_code"],
                        "reg": c["tax_regime"],
                        "opt": c["cbs_ibs_option"],
                        "sec": c["sector_profile"],
                    },
                ).scalar_one()
            )
        )


def _zip_of(ds: CompanyDataset) -> bytes:
    return make_zip({f"{d.access_key}.xml": render_document(d).encode() for d in ds.documents})


def _issues_by_key(client: Any, headers: dict[str, str], company_id: uuid.UUID) -> Any:
    docs: dict[str, str] = {}
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 200}
        if cursor:
            params["cursor"] = cursor
        page = client.get(
            f"/api/v1/companies/{company_id}/documents", headers=headers, params=params
        ).json()
        docs.update({d["id"]: d["access_key"] for d in page["items"]})
        cursor = page["next_cursor"]
        if not cursor:
            break
    by_key: dict[str, set[str]] = defaultdict(set)
    cursor = None
    while True:
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor
        page = client.get(
            f"/api/v1/companies/{company_id}/issues", headers=headers, params=params
        ).json()
        for issue in page["items"]:
            if issue["document_id"] and issue["severity"] != "info":
                by_key[docs[issue["document_id"]]].add(issue["code"])
        cursor = page["next_cursor"]
        if not cursor:
            break
    return docs, by_key


@pytest.mark.parametrize(
    "profile",
    ["padaria", "oficina_mecanica", "clinica_odontologica", "distribuidora", "software_house"],
)
def test_import_detects_injected_errors(
    client: Any, world: World, owner_session: Session, profile: str
) -> None:
    ds = _dataset(profile)
    company_id = _insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.analyst_a)

    response = upload(client, headers, company_id, "notas.zip", _zip_of(ds))
    assert response.status_code == 202, response.text
    batch = client.get(f"/api/v1/ingestion/batches/{response.json()['id']}", headers=headers)
    body = batch.json()
    assert body["status"] == "done", body["errors"][:3]
    assert body["succeeded"] == body["total_files"] == len(ds.documents)
    assert body["failed"] == 0

    docs, by_key = _issues_by_key(client, headers, company_id)
    assert len(docs) == len(ds.documents)
    injected = [d for d in ds.documents if d.injected_error]
    assert injected, "o perfil deveria ter erros injetados"
    for d in ds.documents:
        expected = {
            "missing_cbs_ibs": "VAL-003",
            "divergent_rate": "VAL-004",
            "invalid_ncm": "VAL-006",
            "inconsistent_total": "VAL-008",
            "out_of_period": "VAL-010",
        }.get(d.injected_error or "")
        found = by_key.get(d.access_key, set())
        if expected:
            assert expected in found, (d.access_key, d.injected_error, found)
        else:
            assert not found, (d.access_key, found)  # sem falsos positivos


def test_reupload_creates_no_duplicates(client: Any, world: World, owner_session: Session) -> None:
    ds = _dataset("oficina_mecanica", seed=11)
    company_id = _insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.admin_a)
    data = _zip_of(ds)
    first = upload(client, headers, company_id, "a.zip", data).json()
    issues_before = client.get(
        f"/api/v1/companies/{company_id}/issues/summary", headers=headers
    ).json()
    second = upload(client, headers, company_id, "a.zip", data).json()
    batch = client.get(f"/api/v1/ingestion/batches/{second['id']}", headers=headers).json()
    assert batch["status"] == "done"
    assert batch["duplicates"] == first["total_files"]
    assert batch["succeeded"] == 0
    count = owner_session.execute(
        text("SELECT count(*) FROM fiscal_document WHERE company_id = :c"), {"c": company_id}
    ).scalar_one()
    assert count == len(ds.documents)
    issues_after = client.get(
        f"/api/v1/companies/{company_id}/issues/summary", headers=headers
    ).json()
    assert issues_after == issues_before


def _single_doc_xml(ds: CompanyDataset) -> tuple[str, str]:
    doc = next(d for d in ds.documents if d.doc_type == "nfe" and not d.injected_error)
    return doc.access_key, render_document(doc)


def test_xxe_upload_does_not_leak_files(client: Any, world: World, owner_session: Session) -> None:
    ds = _dataset("distribuidora", seed=5)
    company_id = _insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.admin_a)
    payload = (
        b'<?xml version="1.0"?>\n<!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>\n'
        b'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">&xxe;</nfeProc>'
    )
    response = upload(client, headers, company_id, "xxe.xml", payload)
    assert response.status_code == 202
    batch = client.get(f"/api/v1/ingestion/batches/{response.json()['id']}", headers=headers)
    body = batch.json()
    assert body["status"] == "failed"
    assert body["errors"][0]["code"] == "xml_forbidden"
    assert "root:" not in batch.text


def test_upload_rejections(client: Any, world: World) -> None:
    headers = login(client, world.admin_a)
    company = world.company_a2
    evil = make_zip({"../../evil.xml": b"<a/>"})
    r = upload(client, headers, company, "evil.zip", evil)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "zip_path_traversal"
    r = upload(client, headers, company, "x.pdf", b"%PDF-1.4")
    assert r.status_code == 415
    r = upload(client, headers, company, "vazio.xml", b"")
    assert r.status_code == 422


def test_zip_bomb_limit(client: Any, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_zip_uncompressed_mb", 1)
    headers = login(client, world.admin_a)
    bomb = make_zip({"a.xml": b"<a>" + b"0" * 3_000_000 + b"</a>"})
    r = upload(client, headers, world.company_a2, "bomba.zip", bomb)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "zip_too_large"


def test_upload_size_limit(client: Any, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    headers = login(client, world.admin_a)
    r = upload(client, headers, world.company_a2, "g.xml", b"<a>" + b"x" * 1_100_000 + b"</a>")
    assert r.status_code == 413


def _with_key(xml: str, old_key: str, new_key: str) -> bytes:
    return xml.replace(old_key, new_key).encode()


def test_fatal_identifier_errors(client: Any, world: World, owner_session: Session) -> None:
    ds = _dataset("distribuidora", seed=8)
    company_id = _insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.admin_a)
    key, xml = _single_doc_xml(ds)

    bad_dv = key[:43] + str((int(key[43]) + 1) % 10)
    r = upload(client, headers, company_id, "dv.xml", _with_key(xml, key, bad_dv))
    batch = client.get(f"/api/v1/ingestion/batches/{r.json()['id']}", headers=headers).json()
    assert batch["status"] == "failed"
    assert batch["errors"][0]["code"] == "VAL-001"

    issuer = key[6:20]
    bad_cnpj = issuer[:12] + ("00" if issuer[12:] != "00" else "11")
    body = key[:6] + bad_cnpj + key[20:43]
    new_key = body + access_key_check_digit(body)
    r = upload(
        client,
        headers,
        company_id,
        "cnpj.xml",
        xml.replace(key, new_key).replace(issuer, bad_cnpj).encode(),
    )
    batch = client.get(f"/api/v1/ingestion/batches/{r.json()['id']}", headers=headers).json()
    assert batch["errors"][0]["code"] == "VAL-002"

    issues = client.get(
        f"/api/v1/companies/{company_id}/issues", headers=headers, params={"severity": "error"}
    ).json()["items"]
    assert {i["code"] for i in issues} == {"VAL-001", "VAL-002"}
    assert all(i["document_id"] is None for i in issues)
    company = client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert company["risk"]["level"] == "red"


def test_document_of_another_company_is_rejected(
    client: Any, world: World, owner_session: Session
) -> None:
    ds = _dataset("padaria", seed=21)
    headers = login(client, world.admin_a)
    _, xml = _single_doc_xml(_dataset("distribuidora", seed=22))
    company_id = _insert_company(owner_session, world.firm_a, ds)
    r = upload(client, headers, company_id, "outra.xml", xml.encode())
    batch = client.get(f"/api/v1/ingestion/batches/{r.json()['id']}", headers=headers).json()
    assert batch["status"] == "failed"
    assert batch["errors"][0]["code"] == "direction_mismatch"


def test_documents_endpoints_and_issue_workflow(
    client: Any, world: World, owner_session: Session
) -> None:
    ds = _dataset("distribuidora", seed=4, error_rate="0.5")
    company_id = _insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.analyst_a)
    upload(client, headers, company_id, "notas.zip", _zip_of(ds))

    first = client.get(
        f"/api/v1/companies/{company_id}/documents", headers=headers, params={"limit": 5}
    ).json()
    assert len(first["items"]) == 5
    assert first["next_cursor"]
    second = client.get(
        f"/api/v1/companies/{company_id}/documents",
        headers=headers,
        params={"limit": 5, "cursor": first["next_cursor"]},
    ).json()
    assert not {d["id"] for d in first["items"]} & {d["id"] for d in second["items"]}

    inbound = client.get(
        f"/api/v1/companies/{company_id}/documents",
        headers=headers,
        params={"direction": "inbound", "limit": 200},
    ).json()["items"]
    assert inbound
    assert all(d["direction"] == "inbound" for d in inbound)

    flagged = client.get(
        f"/api/v1/companies/{company_id}/documents",
        headers=headers,
        params={"with_issues": "true", "limit": 1},
    ).json()["items"][0]
    detail = client.get(f"/api/v1/documents/{flagged['id']}", headers=headers).json()
    assert detail["items"]
    assert detail["issues"]
    assert detail["parse_version"].startswith("nf")

    summary = client.get(f"/api/v1/companies/{company_id}/issues/summary", headers=headers).json()
    assert summary
    assert all(g["title"] for g in summary)

    issue = detail["issues"][0]
    r = client.patch(f"/api/v1/issues/{issue['id']}", headers=headers, json={"status": "resolved"})
    assert r.status_code == 200
    assert r.json()["status"] == "resolved"
    assert (
        client.patch(
            f"/api/v1/issues/{issue['id']}", headers=headers, json={"status": "xyz"}
        ).status_code
        == 422
    )
    audit = owner_session.execute(
        text("SELECT count(*) FROM audit_log WHERE action = 'issue.status_update'")
    ).scalar_one()
    assert audit == 1

    # Isolamento: outro escritório não vê lote, notas nem inconsistências.
    other = login(client, world.admin_b)
    assert client.get(f"/api/v1/documents/{flagged['id']}", headers=other).status_code == 404
    assert client.get(f"/api/v1/companies/{company_id}/documents", headers=other).status_code == 404
    assert (
        client.patch(
            f"/api/v1/issues/{issue['id']}", headers=other, json={"status": "open"}
        ).status_code
        == 404
    )
    assert client.get("/api/v1/validation/catalog", headers=other).status_code == 200


def test_upload_permissions(client: Any, world: World) -> None:
    owner = login(client, world.owner_a1)
    r = upload(client, owner, world.company_a1, "a.xml", b"<a/>")
    assert r.status_code == 403
    other = login(client, world.admin_b)
    r = upload(client, other, world.company_a1, "a.xml", b"<a/>")
    assert r.status_code == 404
    admin = login(client, world.admin_a)
    batch = upload(client, admin, world.company_a1, "a.xml", b"<a/>").json()
    assert client.get(f"/api/v1/ingestion/batches/{batch['id']}", headers=other).status_code == 404
    assert (
        client.get(f"/api/v1/companies/{world.company_a1}/batches", headers=admin).json()[0]["id"]
        == batch["id"]
    )
