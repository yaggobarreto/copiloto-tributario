"""Isolamento entre clientes (SPEC §7.3 e §19.2) — pela API e direto no banco (RLS)."""

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.models import Company, FiscalDocument
from app.db.session import get_session_factory, load_tenant_context, set_rls
from tests_api_helpers import World, login

pytestmark = pytest.mark.db

BUSINESS_TABLES = (
    "accounting_firm",
    "company",
    "membership",
    "fiscal_document",
    "fiscal_document_item",
    "validation_issue",
    "simulation",
    "report",
    "ai_explanation",
    "ingestion_batch",
    "portfolio_run",
    "audit_log",
)


def _user_id(owner_session: Session, email: str) -> uuid.UUID:
    return uuid.UUID(
        str(
            owner_session.execute(
                text("SELECT id FROM app_user WHERE email=:e"), {"e": email}
            ).scalar_one()
        )
    )


def _add_document(owner_session: Session, company_id: uuid.UUID, key_suffix: str) -> None:
    owner_session.execute(
        text(
            "INSERT INTO fiscal_document (company_id, access_key, doc_type, direction, issue_date,"
            " issuer_cnpj, total_amount, raw_storage_key, parse_version) VALUES (:c, :k, 'nfe',"
            " 'outbound', '2027-01-10', '11444777000161', 100, 'x', 'test')"
        ),
        {"c": company_id, "k": key_suffix.rjust(44, "0")},
    )
    owner_session.commit()


# ----- pela API ---------------------------------------------------------------------


def test_firm_admin_sees_only_own_companies(client: Any, world: World) -> None:
    headers = login(client, world.admin_a)
    page = client.get(f"/api/v1/firms/{world.firm_a}/companies", headers=headers).json()
    names = [c["legal_name"] for c in page["items"]]
    assert names == ["Alfa Ltda", "Beta Ltda"]
    assert page["items"][0]["risk"]["level"] == "yellow"  # Simples sem opção de CBS/IBS
    assert page["items"][1]["risk"]["level"] == "green"

    assert client.get(f"/api/v1/firms/{world.firm_b}/companies", headers=headers).status_code == 404
    assert client.get(f"/api/v1/companies/{world.company_b1}", headers=headers).status_code == 404
    patch = client.patch(
        f"/api/v1/companies/{world.company_b1}", json={"trade_name": "x"}, headers=headers
    )
    assert patch.status_code == 404


def test_other_firm_cannot_read_firm_a(client: Any, world: World) -> None:
    headers = login(client, world.admin_b)
    assert client.get(f"/api/v1/companies/{world.company_a1}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/firms/{world.firm_a}", headers=headers).status_code == 404


def test_business_owner_scope(client: Any, world: World) -> None:
    headers = login(client, world.owner_a1)
    assert client.get(f"/api/v1/companies/{world.company_a1}", headers=headers).status_code == 200
    # Outra empresa do MESMO escritório: invisível.
    assert client.get(f"/api/v1/companies/{world.company_a2}", headers=headers).status_code == 404
    # Vê o escritório (white-label), mas não lista a carteira.
    assert client.get(f"/api/v1/firms/{world.firm_a}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/firms/{world.firm_a}/companies", headers=headers).status_code == 404
    # Não altera regime: ação da equipe do escritório.
    r = client.patch(
        f"/api/v1/companies/{world.company_a1}",
        json={"cbs_ibs_option": "simples_hibrido"},
        headers=headers,
    )
    assert r.status_code == 403


def test_create_and_update_company(client: Any, world: World) -> None:
    headers = login(client, world.analyst_a)
    body = {
        "cnpj": "11.222.333/0001-81",
        "legal_name": "Delta Ltda",
        "state": "SP",
        "tax_regime": "simples",
        "sector_profile": "servicos",
    }
    created = client.post(f"/api/v1/firms/{world.firm_a}/companies", json=body, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["cnpj"] == "11222333000181"
    dup = client.post(f"/api/v1/firms/{world.firm_a}/companies", json=body, headers=headers)
    assert dup.status_code == 409
    bad = client.post(
        f"/api/v1/firms/{world.firm_a}/companies",
        json={**body, "cnpj": "11222333000182"},
        headers=headers,
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"

    company_id = created.json()["id"]
    ok = client.patch(
        f"/api/v1/companies/{company_id}",
        json={"cbs_ibs_option": "simples_hibrido"},
        headers=headers,
    )
    assert ok.json()["cbs_ibs_option"] == "simples_hibrido"
    invalid = client.patch(
        f"/api/v1/companies/{world.company_a2}",
        json={"cbs_ibs_option": "simples_padrao"},
        headers=headers,
    )
    assert invalid.status_code == 422


def test_branding_requires_firm_admin(client: Any, world: World) -> None:
    analyst = login(client, world.analyst_a)
    url = f"/api/v1/firms/{world.firm_a}/branding"
    assert client.patch(url, json={"primary_color": "#FFC20E"}, headers=analyst).status_code == 403
    admin = login(client, world.admin_a)
    r = client.patch(
        url, json={"primary_color": "#ffc20e", "report_footer": "Rodapé"}, headers=admin
    )
    assert r.status_code == 200
    assert r.json()["branding"]["primary_color"] == "#FFC20E"
    assert client.patch(url, json={"primary_color": "amarelo"}, headers=admin).status_code == 422
    assert client.patch(url, json={"logo_url": "http://x"}, headers=admin).status_code == 422


def test_companies_search_and_pagination(client: Any, world: World) -> None:
    headers = login(client, world.admin_a)
    url = f"/api/v1/firms/{world.firm_a}/companies"
    first = client.get(url, params={"limit": 1}, headers=headers).json()
    assert len(first["items"]) == 1
    assert first["next_cursor"]
    second = client.get(
        url, params={"limit": 1, "cursor": first["next_cursor"]}, headers=headers
    ).json()
    assert second["items"][0]["legal_name"] == "Beta Ltda"
    assert second["next_cursor"] is None
    found = client.get(url, params={"q": "alfa"}, headers=headers).json()
    assert [c["legal_name"] for c in found["items"]] == ["Alfa Ltda"]
    by_risk = client.get(url, params={"risk": "green"}, headers=headers).json()
    assert [c["legal_name"] for c in by_risk["items"]] == ["Beta Ltda"]
    bad = client.get(url, params={"cursor": "%%%"}, headers=headers)
    assert bad.status_code == 400


# ----- direto no banco, com o usuário da aplicação -----------------------------------------


def test_app_role_cannot_bypass_rls(world: World, owner_session: Session) -> None:
    role = owner_session.execute(
        text("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = 'app_user'")
    ).one()
    assert role == (False, False)
    rows = owner_session.execute(
        text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, pg_get_userbyid(c.relowner)"
            " FROM pg_class c WHERE c.relname = ANY(:t) AND c.relkind = 'r'"
        ),
        {"t": list(BUSINESS_TABLES)},
    ).all()
    assert len(rows) == len(BUSINESS_TABLES)
    for name, enabled, forced, owner in rows:
        assert enabled, name
        assert forced, name
        assert owner != "app_user", name


def test_rls_blocks_cross_tenant_sql(world: World, owner_session: Session) -> None:
    _add_document(owner_session, world.company_a1, "1")
    _add_document(owner_session, world.company_b1, "2")
    admin_a = _user_id(owner_session, world.admin_a)

    with get_session_factory()() as s, s.begin():
        ctx = load_tenant_context(s, admin_a)
        assert ctx.company_ids == {world.company_a1, world.company_a2}
        # Leitura e listagem: só dados do escritório A.
        assert s.scalar(select(func.count()).select_from(FiscalDocument)) == 1
        assert {c.legal_name for c in s.scalars(select(Company))} == {"Alfa Ltda", "Beta Ltda"}
        assert s.get(Company, world.company_b1) is None
        # Alteração e exclusão de dados de B não afetam nenhuma linha.
        upd = s.execute(
            update(FiscalDocument)
            .where(FiscalDocument.company_id == world.company_b1)
            .values(total_amount=1)
        )
        assert upd.rowcount == 0
        dele = s.execute(
            delete(FiscalDocument).where(FiscalDocument.company_id == world.company_b1)
        )
        assert dele.rowcount == 0

    # Inserção de dados em empresa de outro escritório é recusada pelo banco.
    with get_session_factory()() as s, s.begin():
        load_tenant_context(s, admin_a)
        blocked = FiscalDocument(
            company_id=world.company_b1,
            access_key="9" * 44,
            doc_type="nfe",
            direction="outbound",
            issue_date=date(2027, 1, 1),
            issuer_cnpj="1" * 14,
            total_amount=1,
            raw_storage_key="x",
            parse_version="t",
        )
        s.add(blocked)
        with pytest.raises(DBAPIError, match="row-level security"):
            s.flush()

    # Sem contexto, nada é visível; o documento de B continua intacto.
    with get_session_factory()() as s, s.begin():
        set_rls(s, user_id=None, firm_ids=(), company_ids=())
        assert s.scalar(select(func.count()).select_from(FiscalDocument)) == 0
        assert s.scalar(select(func.count()).select_from(Company)) == 0
    remaining = owner_session.execute(
        text("SELECT total_amount FROM fiscal_document WHERE company_id = :c"),
        {"c": world.company_b1},
    ).scalar_one()
    assert remaining == 100


def test_business_owner_sql_scope(world: World, owner_session: Session) -> None:
    _add_document(owner_session, world.company_a1, "3")
    _add_document(owner_session, world.company_a2, "4")
    owner = _user_id(owner_session, world.owner_a1)
    with get_session_factory()() as s, s.begin():
        ctx = load_tenant_context(s, owner)
        assert ctx.company_ids == {world.company_a1}
        assert ctx.firm_ids == frozenset()
        docs = s.scalars(select(FiscalDocument)).all()
        assert [d.company_id for d in docs] == [world.company_a1]
