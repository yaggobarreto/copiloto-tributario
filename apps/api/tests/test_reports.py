"""Relatórios PDF white-label e download por link assinado (Etapa 7)."""

import importlib.util
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.reports import service as report_service
from app.storage import sign_download
from tests_api_helpers import World, dataset, insert_company, login, upload, zip_of

pytestmark = pytest.mark.db
PERIOD = {"period_start": "2026-01-01", "period_end": "2026-03-31"}
LOGO = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4"
    "DwABBAEAwS2OUAAAAABJRU5ErkJggg=="
)


def _weasyprint_works() -> bool:
    if importlib.util.find_spec("weasyprint") is None:
        return False
    try:
        import weasyprint  # noqa: F401
    except OSError:  # bibliotecas do sistema (Pango) ausentes, comum no Windows
        return False
    return True


WEASYPRINT = _weasyprint_works()


@pytest.fixture
def rendered() -> Iterator[dict[str, Any]]:
    """Guarda o HTML enviado ao conversor; usa o WeasyPrint real quando disponível."""
    captured: dict[str, Any] = {}

    def renderer(html: str) -> bytes:
        captured["html"] = html
        if WEASYPRINT:
            return report_service.html_to_pdf(html)
        return b"%PDF-1.7\n% conversor de teste\n"

    report_service.set_renderer(renderer)
    yield captured
    report_service.set_renderer(report_service.html_to_pdf)


@pytest.fixture
def company(client: Any, world: World, owner_session: Session) -> dict[str, Any]:
    ds = dataset("distribuidora", seed=41, error_rate="0.1")
    company_id = insert_company(owner_session, world.firm_a, ds)
    headers = login(client, world.admin_a)
    assert upload(client, headers, company_id, "n.zip", zip_of(ds)).status_code == 202
    return {"id": company_id, "headers": headers, "name": ds.company.to_dict()["trade_name"]}


def _url(company: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/companies/{company['id']}{path}"


def test_report_requires_a_regime_simulation(client: Any, company: dict[str, Any]) -> None:
    r = client.post(_url(company, "/reports"), headers=company["headers"], json={})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "report_unavailable"


def test_report_is_generated_with_branding_and_downloaded(
    client: Any,
    world: World,
    company: dict[str, Any],
    rendered: dict[str, Any],
    owner_session: Session,
) -> None:
    h = company["headers"]
    branding = {"primary_color": "#1a3d7c", "logo_url": LOGO, "report_footer": "Rodapé do teste"}
    assert (
        client.patch(f"/api/v1/firms/{world.firm_a}/branding", headers=h, json=branding)
    ).status_code == 200
    sim = client.post(
        _url(company, "/simulations/regime"),
        headers=h,
        json={**PERIOD, "projection_date": "2027-01-01"},
    ).json()
    pricing = client.post(
        _url(company, "/simulations/pricing"),
        headers=h,
        json={
            "reference_date": "2027-01-01",
            "unit_cost": "50.00",
            "target_margin_pct": "0.20",
            "product_ref": "Produto de teste",
        },
    )
    assert pricing.status_code == 201, pricing.text

    r = client.post(_url(company, "/reports"), headers=h, json={})
    assert r.status_code == 202, r.text
    report = r.json()
    assert report["simulation_ids"] == [sim["id"], pricing.json()["id"]]

    got = client.get(f"/api/v1/reports/{report['id']}", headers=h).json()
    assert got["status"] == "ready", got
    assert got["filename"].startswith("relatorio-")
    assert got["download_url"].startswith("/api/v1/files/")

    html = rendered["html"]
    assert report_service.LEGAL_NOTICE in html
    assert "#1A3D7C" in html  # cor do escritório (normalizada pelo PATCH)
    assert "#FFFFFF" in html  # texto branco sobre cor escura
    assert LOGO in html
    assert company["name"] in html
    assert "Rodapé do teste" in html
    assert "2027.01.0-example" in html
    assert "Produto de teste" in html
    for heading in ("Resumo executivo", "Comparação de regimes", "Impacto em preço", "Próximos"):
        assert heading in html

    file = client.get(got["download_url"])
    assert file.status_code == 200
    assert file.headers["content-type"] == "application/pdf"
    assert "attachment" in file.headers["content-disposition"]
    assert file.content.startswith(b"%PDF")
    if WEASYPRINT:
        assert len(file.content) > 10_000

    listing = client.get(_url(company, "/reports"), headers=h).json()
    assert [x["id"] for x in listing] == [report["id"]]
    assert listing[0]["download_url"] is None  # link só no detalhe, que é auditado

    actions = dict(
        owner_session.execute(
            text("SELECT action, count(*) FROM audit_log WHERE target_id = :i GROUP BY action"),
            {"i": report["id"]},
        ).all()
    )
    assert actions == {"report.create": 1, "report.generate": 1, "report.download": 1}


def test_report_permissions(client: Any, world: World, company: dict[str, Any]) -> None:
    h = company["headers"]
    client.post(_url(company, "/simulations/regime"), headers=h, json=PERIOD)
    report = client.post(_url(company, "/reports"), headers=h, json={}).json()
    for email in (world.admin_b, world.owner_a1):
        other = login(client, email)
        assert client.get(f"/api/v1/reports/{report['id']}", headers=other).status_code == 404
        r = client.post(_url(company, "/reports"), headers=other, json={})
        assert r.status_code == 404
        assert client.get(_url(company, "/reports"), headers=other).status_code == 404


def test_report_rejects_simulation_from_another_company(
    client: Any, world: World, company: dict[str, Any]
) -> None:
    h = company["headers"]
    sim = client.post(_url(company, "/simulations/regime"), headers=h, json=PERIOD).json()
    other = {"id": world.company_a2, "headers": h}
    r = client.post(_url(other, "/reports"), headers=h, json={"simulation_id": sim["id"]})
    assert r.status_code == 409


def test_report_failure_is_recorded(client: Any, company: dict[str, Any]) -> None:
    h = company["headers"]
    client.post(_url(company, "/simulations/regime"), headers=h, json=PERIOD)

    def broken(html: str) -> bytes:
        raise RuntimeError("sem fontes")

    report_service.set_renderer(broken)
    try:
        report = client.post(_url(company, "/reports"), headers=h, json={}).json()
    finally:
        report_service.set_renderer(report_service.html_to_pdf)
    got = client.get(f"/api/v1/reports/{report['id']}", headers=h).json()
    assert got["status"] == "failed"
    assert got["error"] == "falha ao gerar o PDF; tente novamente"
    assert got["download_url"] is None


def test_signed_links_reject_tampering_and_expiry(client: Any) -> None:
    expired = sign_download("reports/x/y.pdf", -1, "a.pdf")
    assert client.get(f"/api/v1/files/{expired}").status_code == 404
    valid = sign_download("reports/x/y.pdf", 60, "a.pdf")
    sig = valid.split(".")[1]
    forged = sign_download("raw/other.xml", 60, "a.pdf").split(".")[0] + "." + sig
    assert client.get(f"/api/v1/files/{forged}").status_code == 404
    assert client.get("/api/v1/files/lixo").status_code == 404
    assert client.get(f"/api/v1/files/{valid}").status_code == 404  # arquivo inexistente


def test_pdf_renderer_blocks_external_resources() -> None:
    for url in ("https://exemplo.com/logo.png", "file:///etc/passwd", "http://169.254.169.254/"):
        with pytest.raises(report_service.ReportError):
            report_service.check_resource(url)


def test_text_color_on_brand_color() -> None:
    assert report_service._text_on("#FFC20E") == "#000000"
    assert report_service._text_on("#1A3D7C") == "#FFFFFF"
