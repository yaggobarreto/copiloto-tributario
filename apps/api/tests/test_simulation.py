"""Simulações, carteira, IA e conjuntos de regras (Etapa 5)."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.ai import service as ai_service
from app.modules.ai.numbers import allowed_numbers, brl, numbers_in, pct, unknown_numbers
from tests_api_helpers import World, dataset, insert_company, login, upload, zip_of

pytestmark = pytest.mark.db
PERIOD = {"period_start": "2026-01-01", "period_end": "2026-03-31"}


@pytest.fixture
def imported(client: Any, world: World, owner_session: Session) -> dict[str, Any]:
    ds = dataset("distribuidora", seed=31, error_rate="0.1")
    company_id = insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.admin_a)
    assert upload(client, headers, company_id, "n.zip", zip_of(ds)).status_code == 202
    return {"company_id": company_id, "headers": headers, "dataset": ds}


def _regime(client: Any, imported: dict[str, Any], **extra: Any) -> Any:
    return client.post(
        f"/api/v1/companies/{imported['company_id']}/simulations/regime",
        headers=imported["headers"],
        json={**PERIOD, **extra},
    )


def test_regime_simulation_is_stored_with_versions_and_trace(
    client: Any, imported: dict[str, Any], owner_session: Session
) -> None:
    r = _regime(client, imported)
    assert r.status_code == 201, r.text
    sim = r.json()
    out = sim["output"]
    assert sim["rule_set_version"] == out["rule_set_version"] == "2027.01.0-example"
    assert sim["engine_version"] == out["engine_version"]
    assert out["trace"]
    assert out["scenarios"]
    assert out["summary"]["documents"] > 0
    assert sim["input"]["sales"]["rows"]
    assert sim["input"]["sales"]["columns"][0] == "description"
    row = owner_session.execute(
        text("SELECT rule_set_version, engine_version FROM simulation WHERE id = :i"),
        {"i": sim["id"]},
    ).one()
    assert row == (sim["rule_set_version"], sim["engine_version"])
    actions = owner_session.execute(
        text("SELECT count(*) FROM audit_log WHERE action = 'simulation.regime'")
    ).scalar_one()
    assert actions == 1

    projected = _regime(client, imported, projection_date="2027-01-01").json()
    base_net = Decimal(out["scenarios"][-1]["net_total"])
    projected_net = Decimal(projected["output"]["scenarios"][-1]["net_total"])
    assert projected_net > base_net  # alíquota de 2027 (EXEMPLO) maior que a de teste de 2026

    got = client.get(f"/api/v1/simulations/{sim['id']}", headers=imported["headers"])
    assert got.json()["id"] == sim["id"]
    listing = client.get(
        f"/api/v1/companies/{imported['company_id']}/simulations",
        headers=imported["headers"],
        params={"kind": "regime"},
    ).json()
    assert len(listing) == 2
    assert listing[0]["summary"]["projection_date"] == "2027-01-01"


def test_simulation_permissions(client: Any, world: World, imported: dict[str, Any]) -> None:
    sim = _regime(client, imported).json()
    other = login(client, world.admin_b)
    assert client.get(f"/api/v1/simulations/{sim['id']}", headers=other).status_code == 404
    r = client.post(
        f"/api/v1/companies/{imported['company_id']}/simulations/regime", headers=other, json=PERIOD
    )
    assert r.status_code == 404
    owner = login(client, world.owner_a1)
    r = client.post(
        f"/api/v1/companies/{world.company_a1}/simulations/regime", headers=owner, json=PERIOD
    )
    assert r.status_code == 403
    bad = {"period_start": "2026-03-01", "period_end": "2026-01-01"}
    r = client.post(
        f"/api/v1/companies/{imported['company_id']}/simulations/regime",
        headers=imported["headers"],
        json=bad,
    )
    assert r.status_code == 422


def test_pricing_simulation(client: Any, imported: dict[str, Any]) -> None:
    url = f"/api/v1/companies/{imported['company_id']}/simulations/pricing"
    h = imported["headers"]
    base = {"reference_date": "2027-03-01", "unit_cost": "100.00", "variable_expenses_pct": "0.10"}
    r = client.post(url, headers=h, json={**base, "target_margin_pct": "0.20"})
    assert r.status_code == 201, r.text
    out = r.json()["output"]
    assert Decimal(out["final_price"]) > Decimal("142")
    assert out["trace"]
    price = out["final_price"]
    back = client.post(url, headers=h, json={**base, "price": price}).json()["output"]
    assert Decimal(back["margin_pct"]).quantize(Decimal("0.01")) == Decimal("0.20")
    assert client.post(url, headers=h, json=base).status_code == 422
    old = {**base, "reference_date": "2020-01-01", "target_margin_pct": "0.2"}
    r = client.post(url, headers=h, json=old)
    assert r.status_code == 422


def test_overview_and_products(client: Any, imported: dict[str, Any]) -> None:
    cid, h = imported["company_id"], imported["headers"]
    ov = client.get(f"/api/v1/companies/{cid}/overview", headers=h).json()
    assert ov["documents"] > 0
    assert Decimal(ov["revenue"]) > 0
    assert ov["period_start"] == "2026-01-01"
    assert ov["period_end"] == "2026-03-31"
    assert ov["last_regime_simulation"] is None
    _regime(client, imported)
    ov = client.get(f"/api/v1/companies/{cid}/overview", headers=h).json()
    assert ov["last_regime_simulation"]["kind"] == "regime"
    assert ov["estimated_net_cbs_ibs"] is not None
    products = client.get(f"/api/v1/companies/{cid}/products", headers=h).json()
    assert products
    assert Decimal(products[0]["average_unit_price"]) > 0


def test_portfolio_simulation(
    client: Any, world: World, imported: dict[str, Any], owner_session: Session
) -> None:
    h = imported["headers"]
    r = client.post(f"/api/v1/firms/{world.firm_a}/simulations/portfolio", headers=h, json=PERIOD)
    assert r.status_code == 202, r.text
    run = client.get(f"/api/v1/portfolio-runs/{r.json()['id']}", headers=h).json()
    assert run["status"] == "done", run
    assert run["total"] == run["done"] == 3  # a1, a2 e a importada
    ranking = run["result"]["ranking"]
    assert len(ranking) == 3
    assert ranking[0]["simulation_id"]
    runs = client.get(f"/api/v1/firms/{world.firm_a}/portfolio-runs", headers=h).json()
    assert runs[0]["id"] == run["id"]
    other = login(client, world.admin_b)
    assert client.get(f"/api/v1/portfolio-runs/{run['id']}", headers=other).status_code == 404
    r = client.post(
        f"/api/v1/firms/{world.firm_a}/simulations/portfolio", headers=other, json=PERIOD
    )
    assert r.status_code == 404
    sims = owner_session.execute(text("SELECT count(*) FROM simulation")).scalar_one()
    assert sims == 3
    # A empresa Simples sem opção de CBS/IBS segue com decisão pendente; a importada ganha variação.
    companies = client.get(f"/api/v1/firms/{world.firm_a}/companies", headers=h).json()["items"]
    assert all(c["risk"]["last_simulation_at"] for c in companies)


# ----- IA -----------------------------------------------------------------------------


def test_number_verifier() -> None:
    assert brl(Decimal("1234.5")) == "R$ 1.234,50"
    assert brl(Decimal("-0.004")) == "R$ 0,00"
    assert pct(Decimal("0.0880")) == "8,80%"
    assert numbers_in("R$ 1.234,56 e 8,8% em 2027") == [
        Decimal("1234.56"),
        Decimal("8.8"),
        Decimal("2027"),
    ]
    allowed = allowed_numbers(['{"carga": "R$ 1.234,56", "taxa": "8,80%"}'])
    assert unknown_numbers("A carga é R$ 1.234,56 (8,8%).", allowed) == []
    assert unknown_numbers("Cerca de R$ 1.235 por mês.", allowed) == []  # arredondado
    assert unknown_numbers("Economia de R$ 500,00.", allowed) == [Decimal("500.00")]


@pytest.fixture
def ai_on(monkeypatch: pytest.MonkeyPatch) -> Any:
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ai_api_key", SecretStr("chave-de-teste"))
    original = ai_service.get_generator()
    yield settings
    ai_service.set_generator(original)


def _explain(client: Any, imported: dict[str, Any], sim_id: str) -> Any:
    r = client.post(f"/api/v1/simulations/{sim_id}/explanation", headers=imported["headers"])
    assert r.status_code == 200, r.text
    return r.json()


def test_explanation_without_api_key_uses_template(client: Any, imported: dict[str, Any]) -> None:
    sim = _regime(client, imported).json()
    first = _explain(client, imported, sim["id"])
    assert first["source"] == "template"
    assert first["cached"] is False
    assert "O que muda" in first["content"]
    assert "Por que muda" in first["content"]
    assert first["disclaimer"] == "Simulação. Valide com seu contador."
    second = _explain(client, imported, sim["id"])
    assert second["cached"] is True
    assert second["content"] == first["content"]


def test_template_passes_verifier(client: Any, world: World, imported: dict[str, Any]) -> None:
    from app.modules.ai.facts import facts_for
    from app.modules.ai.template import render

    for kind_json in (
        _regime(client, imported).json(),
        client.post(
            f"/api/v1/companies/{imported['company_id']}/simulations/pricing",
            headers=imported["headers"],
            json={"reference_date": "2027-02-01", "unit_cost": "50", "target_margin_pct": "0.3"},
        ).json(),
    ):
        from app.db.models import Company, Simulation
        from app.db.session import scoped_session

        with scoped_session(company_ids=[imported["company_id"]]) as db:
            sim = db.get(Simulation, kind_json["id"])
            company = db.get(Company, imported["company_id"])
            assert sim is not None
            assert company is not None
            facts = facts_for(sim, company)
            import json

            assert ai_service.verify(render(facts), json.dumps(facts, ensure_ascii=False)) == []


def test_ai_explanation_is_cached_and_counts_tokens(
    client: Any, imported: dict[str, Any], ai_on: Any, owner_session: Session
) -> None:
    calls: list[str] = []

    def fake(model: str, system: str, user: str) -> ai_service.AiReply:
        calls.append(user)
        assert "Use APENAS os números" in system
        start = user.index("{")
        import json

        facts = json.loads(user[start:])
        cur = next(c for c in facts["cenarios"] if c["atual"])
        return ai_service.AiReply(
            f"O que muda\nA carga líquida estimada é {cur['carga_liquida']}.\n"
            "Por que muda\nCBS e IBS substituem tributos atuais.\n"
            "O que avaliar com seu contador\nO regime mais adequado.",
            120,
            80,
        )

    ai_service.set_generator(fake)
    sim = _regime(client, imported).json()
    first = _explain(client, imported, sim["id"])
    assert first["source"] == "ai"
    assert first["model"] == ai_on.ai_model
    second = _explain(client, imported, sim["id"])
    assert second["cached"] is True
    assert len(calls) == 1  # segunda solicitação não chama a IA
    tokens = owner_session.execute(text("SELECT input_tokens, output_tokens FROM ai_usage")).one()
    assert tuple(tokens) == (120, 80)


def test_verifier_rejects_invented_numbers(
    client: Any, imported: dict[str, Any], ai_on: Any
) -> None:
    calls: list[str] = []

    def liar(model: str, system: str, user: str) -> ai_service.AiReply:
        calls.append(user)
        return ai_service.AiReply("O que muda\nVocê vai economizar R$ 98.765,43.", 10, 10)

    ai_service.set_generator(liar)
    sim = _regime(client, imported).json()
    out = _explain(client, imported, sim["id"])
    assert len(calls) == 2  # uma nova tentativa
    assert "somente os números" in calls[1]
    assert out["source"] == "template"
    assert "98.765,43" not in out["content"]


def test_ai_errors_and_cost_limit_fall_back(
    client: Any, imported: dict[str, Any], ai_on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(model: str, system: str, user: str) -> ai_service.AiReply:
        raise ai_service.AiError("API de IA respondeu 529")

    ai_service.set_generator(broken)
    sim = _regime(client, imported).json()
    assert _explain(client, imported, sim["id"])["source"] == "template"

    called: list[int] = []

    def never(model: str, system: str, user: str) -> ai_service.AiReply:
        called.append(1)
        raise AssertionError("não deveria chamar a IA acima do limite")

    ai_service.set_generator(never)
    monkeypatch.setattr(ai_on, "ai_firm_monthly_token_limit", 0)
    sim2 = _regime(client, imported, projection_date="2027-01-01").json()
    out = _explain(client, imported, sim2["id"])
    assert out["source"] == "template"
    assert not called


# ----- conjuntos de regras -------------------------------------------------------------


def test_rule_set_admin(client: Any, world: World) -> None:
    admin = login(client, world.platform_admin)
    analyst = login(client, world.analyst_a)
    active = client.get("/api/v1/rule-sets/active", headers=analyst).json()
    assert active["version"] == "2027.01.0-example"
    assert active["source"] == "seed"
    assert client.get("/api/v1/admin/rule-sets", headers=analyst).status_code == 403

    listed = client.get("/api/v1/admin/rule-sets", headers=admin).json()
    assert any(r["source"] == "seed" for r in listed)
    r = client.post(
        "/api/v1/admin/rule-sets/import-seed", headers=admin, json={"version": active["version"]}
    )
    assert r.status_code == 201, r.text
    assert r.json()["rules"] > 5
    dup = client.post(
        "/api/v1/admin/rule-sets/import-seed", headers=admin, json={"version": active["version"]}
    )
    assert dup.status_code == 409
    assert client.get("/api/v1/rule-sets/active", headers=analyst).json()["source"] == "database"

    draft = {
        "rule_set": {"version": "2028.01.0-test", "description": "Rascunho de teste"},
        "rules": [
            {
                "code": "CBS_STANDARD_RATE",
                "kind": "rate",
                "valid_from": "2028-01-01",
                "parameters": {"rate": "0.0900"},
            }
        ],
    }
    created = client.post("/api/v1/admin/rule-sets", headers=admin, json=draft)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "draft"
    detail = client.get(f"/api/v1/admin/rule-sets/{created.json()['id']}", headers=admin).json()
    assert detail["rule_list"][0]["parameters"] == {"rate": "0.0900"}
    pub = client.post(f"/api/v1/admin/rule-sets/{created.json()['id']}/publish", headers=admin)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    again = client.post(f"/api/v1/admin/rule-sets/{created.json()['id']}/publish", headers=admin)
    assert again.status_code == 409

    bad = {**draft, "rule_set": {"version": "x", "description": "y"}}
    bad["rules"] = [{"code": "lower", "kind": "rate", "valid_from": "2028-01-01", "parameters": {}}]
    assert client.post("/api/v1/admin/rule-sets", headers=admin, json=bad).status_code == 422
