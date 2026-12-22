"""Geração do relatório PDF: dados do banco → HTML (Jinja2) → PDF (WeasyPrint) → storage.

Todos os números vêm de simulações gravadas ou do tax-engine; o texto da IA passa pelo mesmo
verificador da explicação (SPEC §13, §16).
"""

import re
import unicodedata
import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import AccountingFirm, Company, Report, Simulation, ValidationIssue
from app.db.session import scoped_session
from app.modules import audit
from app.modules.ai import template as ai_template
from app.modules.ai.facts import REGIME_LABEL, SCENARIO_LABEL, facts_for
from app.modules.ai.numbers import brl, pct
from app.modules.ai.service import explain
from app.modules.rules import get_engine
from app.modules.simulation.service import top_products
from app.modules.validation.catalog import catalog_info
from app.storage import get_storage
from app.workers.queue import enqueue, task
from tax_engine import OperationItem, TaxContext

log = get_logger("reports")
TEMPLATES = Path(__file__).parent / "templates"
LEGAL_NOTICE = (
    "Este relatório é uma simulação baseada nos dados fornecidos e nas regras vigentes na versão "
    "indicada. Não substitui a análise do profissional contábil responsável."
)
DEFAULT_COLOR = "#FFC20E"
MAX_PRICING = 3
MAX_PRODUCTS = 5
SHORT_LABEL = {
    "simples_padrao": "Simples (CBS/IBS no DAS)",
    "simples_hibrido": "Simples híbrido",
    "regular": "Regular",
}
SEVERITY_LABEL = {"error": "Erro", "warning": "Alerta", "info": "Informação"}

_env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
_env.filters["brl"] = lambda v: brl(Decimal(str(v)))
_env.filters["pct"] = lambda v, places=2: pct(Decimal(str(v)), places)


class ReportError(Exception):
    pass


def storage_key(company_id: uuid.UUID, report_id: uuid.UUID) -> str:
    return f"reports/{company_id}/{report_id}.pdf"


def _slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "empresa"


def filename_for(company: Company, created: datetime) -> str:
    name = company.trade_name or company.legal_name
    return f"relatorio-{_slug(name)}-{created.date().isoformat()}.pdf"


def _date_br(value: str | date | None) -> str | None:
    if value is None:
        return None
    d = value if isinstance(value, date) else date.fromisoformat(value)
    return d.strftime("%d/%m/%Y")


def _text_on(color: str) -> str:
    """Preto ou branco, o que tiver mais contraste sobre a cor da marca."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    luminance = (299 * r + 587 * g + 114 * b) // 1000
    return "#000000" if luminance >= 140 else "#FFFFFF"


def latest_regime(db: Session, company_id: uuid.UUID) -> Simulation | None:
    return db.scalars(
        select(Simulation)
        .where(Simulation.company_id == company_id, Simulation.kind == "regime")
        .order_by(Simulation.created_at.desc())
        .limit(1)
    ).first()


def create_report(
    db: Session,
    company: Company,
    *,
    simulation_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    ip: str | None = None,
) -> Report:
    if simulation_id is not None:
        regime = db.get(Simulation, simulation_id)
        if regime is None or regime.company_id != company.id or regime.kind != "regime":
            raise ReportError("simulação de regime não encontrada para esta empresa")
    else:
        regime = latest_regime(db, company.id)
        if regime is None:
            raise ReportError("rode uma simulação de regime antes de gerar o relatório")
    pricing = list(
        db.scalars(
            select(Simulation.id)
            .where(Simulation.company_id == company.id, Simulation.kind == "pricing")
            .order_by(Simulation.created_at.desc())
            .limit(MAX_PRICING)
        )
    )
    report_id = uuid.uuid4()
    report = Report(
        id=report_id,
        company_id=company.id,
        simulation_ids=[regime.id, *pricing],
        storage_key=storage_key(company.id, report_id),
        status="pending",
        created_by=user_id,
    )
    db.add(report)
    db.flush()
    audit.record(
        db,
        "report.create",
        actor_user_id=user_id,
        firm_id=company.firm_id,
        company_id=company.id,
        target_type="report",
        target_id=report.id,
        ip=ip,
    )
    return report


def _scenario_rows(regime: Simulation) -> list[dict[str, Any]]:
    out = regime.output
    current = out.get("summary", {}).get("current_scenario")
    rows = []
    for s in out.get("scenarios", []):
        rows.append(
            {
                "label": SHORT_LABEL.get(s["scenario"], s["scenario"]),
                "long_label": SCENARIO_LABEL.get(s["scenario"], s["scenario"]),
                "current": s["scenario"] == current,
                "lowest": s["scenario"] == out.get("lowest_burden"),
                "revenue": Decimal(str(s["revenue"])),
                "debits": Decimal(str(s["debit_cbs"])) + Decimal(str(s["debit_ibs"])),
                "credits": Decimal(str(s["credit_cbs"])) + Decimal(str(s["credit_ibs"])),
                "net": Decimal(str(s["net_total"])),
                "rate": Decimal(str(s["effective_rate"])),
                "b2b_credit": Decimal(str(s["b2b_credit_transferred"])),
            }
        )
    return rows


def _chart(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Geometria do gráfico de barras horizontais (SVG). Valores só para desenho."""
    width, label_w, value_w, bar_h, gap = 640, 190, 110, 24, 12
    top = max((r["net"] for r in rows), default=Decimal(0))
    usable = Decimal(width - label_w - value_w)
    bars = []
    for i, r in enumerate(rows):
        share = (r["net"] / top) if top > 0 else Decimal(0)
        length = max(share, Decimal(0)) * usable
        bars.append(
            {
                "y": i * (bar_h + gap),
                "w": str(length.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                "label": r["label"] + (" (atual)" if r["current"] else ""),
                "value": brl(r["net"]),
                "value_x": str(
                    (label_w + length + 8).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                ),
            }
        )
    return {
        "width": width,
        "height": max(len(rows) * (bar_h + gap) - gap, bar_h),
        "label_w": label_w,
        "bar_h": bar_h,
        "bars": bars,
    }


def _products(db: Session, company: Company, reference: date, engine: Any) -> list[dict[str, Any]]:
    context = TaxContext(
        regime=company.tax_regime,  # type: ignore[arg-type]
        state=company.state,
        sector_profile=company.sector_profile,
    )
    rows = []
    for p in top_products(db, company.id, MAX_PRODUCTS):
        if p.average_unit_price <= 0:
            continue
        item = OperationItem(
            description=p.description,
            ncm=p.ncm,
            nbs=p.nbs,
            c_class_trib=p.c_class_trib,
            gross_amount=p.average_unit_price,
        )
        tax = engine.calculate_item(item, reference, context=context)
        rows.append(
            {
                "description": p.description,
                "code": p.ncm or p.nbs or "",
                "revenue": p.revenue,
                "unit_price": p.average_unit_price,
                "rate": tax.cbs_effective_rate + tax.ibs_effective_rate,
                "reduction": tax.reduction_pct,
                "unit_tax": tax.total_tax,
                "price_with_tax": p.average_unit_price + tax.total_tax,
            }
        )
    return rows


def _pricing(db: Session, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    rows = []
    for sid in ids:
        sim = db.get(Simulation, sid)
        if sim is None or sim.kind != "pricing":
            continue
        o = sim.output
        rows.append(
            {
                "product": o.get("product_ref") or "Item genérico",
                "mode": "margem → preço" if sim.input.get("price") is None else "preço → margem",
                "net_cost": Decimal(str(o["net_cost"])),
                "final_price": Decimal(str(o["final_price"])),
                "tax": Decimal(str(o["tax_amount"])),
                "margin": Decimal(str(o["margin_pct"])),
                "rule_set_version": sim.rule_set_version,
            }
        )
    return rows


def _issues(db: Session, company_id: uuid.UUID) -> list[dict[str, Any]]:
    titles = {c["code"]: c["title"] for c in catalog_info()}
    rows = db.execute(
        select(ValidationIssue.code, ValidationIssue.severity, func.count())
        .where(ValidationIssue.company_id == company_id, ValidationIssue.status == "open")
        .group_by(ValidationIssue.code, ValidationIssue.severity)
        .order_by(ValidationIssue.code)
    ).all()
    return [
        {
            "code": code,
            "title": titles.get(code, code),
            "severity": SEVERITY_LABEL.get(sev, sev),
            "count": int(n),
        }
        for code, sev, n in rows
    ]


def _next_steps(company: Company, regime: Simulation, issues: list[dict[str, Any]]) -> list[str]:
    out = regime.output
    current = out.get("summary", {}).get("current_scenario")
    lowest = out.get("lowest_burden")
    steps = []
    errors = sum(i["count"] for i in issues if i["severity"] == "Erro")
    if errors:
        steps.append(
            "Corrigir as notas com erro antes de usar a simulação para decidir (ver seção 4)."
        )
    if company.tax_regime == "simples" and company.cbs_ibs_option is None:
        steps.append(
            "Decidir com o contador a forma de recolher CBS e IBS no Simples "
            "(dentro do DAS ou por fora, no modelo híbrido)."
        )
    if lowest and current and lowest != current:
        steps.append(
            f"Avaliar a mudança para {SCENARIO_LABEL.get(lowest, lowest)}, considerando "
            "também os tributos que não entram nesta simulação."
        )
    steps += [
        "Confirmar se as notas do período representam bem a operação da empresa.",
        "Conversar com os principais clientes empresa sobre o crédito de CBS e IBS que recebem.",
        "Revisar a precificação dos produtos com maior receita (seção 3).",
        "Repetir a simulação quando sair uma nova versão das regras.",
    ]
    return steps


def build_context(db: Session, report: Report) -> dict[str, Any]:
    company = db.get(Company, report.company_id)
    if company is None:
        raise ReportError("empresa não encontrada")
    firm = db.get(AccountingFirm, company.firm_id)
    if firm is None:
        raise ReportError("escritório não encontrado")
    regime = db.get(Simulation, report.simulation_ids[0])
    if regime is None:
        raise ReportError("simulação de regime não encontrada")

    try:
        explanation, _ = explain(db, regime, company)
        summary_text, summary_source = explanation.content, explanation.source
    except Exception as exc:  # a explicação nunca impede o relatório
        log.warning("reports.explanation_failed", error=type(exc).__name__)
        summary_text, summary_source = ai_template.render(facts_for(regime, company)), "template"

    branding = firm.branding or {}
    color = branding.get("primary_color") or DEFAULT_COLOR
    logo = branding.get("logo_url")
    reference = date.fromisoformat(
        regime.input.get("projection_date") or regime.input["period_end"]
    )
    engine = get_engine(db, regime.rule_set_version)
    scenarios = _scenario_rows(regime)
    issues = _issues(db, company.id)
    current_label = SHORT_LABEL.get(
        regime.output.get("summary", {}).get("current_scenario", ""), "-"
    )
    return {
        "firm": {
            "name": firm.name,
            "color": color,
            "on_color": _text_on(color),
            "logo": logo if isinstance(logo, str) and logo.startswith("data:image/") else None,
            "footer": branding.get("report_footer"),
        },
        "company": {
            "name": company.trade_name or company.legal_name,
            "legal_name": company.legal_name,
            "cnpj": _format_cnpj(company.cnpj),
            "regime": REGIME_LABEL.get(company.tax_regime, company.tax_regime),
            "state": company.state,
        },
        "period": {
            "start": _date_br(regime.input.get("period_start")),
            "end": _date_br(regime.input.get("period_end")),
            "rules_of": _date_br(regime.input.get("projection_date")),
            "documents": regime.output.get("summary", {}).get("documents"),
        },
        "generated_at": report.created_at.strftime("%d/%m/%Y %H:%M"),
        "summary": {"text": summary_text, "source": summary_source},
        "scenarios": scenarios,
        "current_label": current_label,
        "lowest_label": SHORT_LABEL.get(regime.output.get("lowest_burden", ""), "-"),
        "variation": regime.output.get("summary", {}).get("estimated_variation_pct"),
        "warnings": regime.output.get("warnings", []),
        "chart": _chart(scenarios),
        "products": _products(db, company, reference, engine),
        "product_reference": _date_br(reference),
        "pricing": _pricing(db, report.simulation_ids[1:]),
        "issues": issues,
        "next_steps": _next_steps(company, regime, issues),
        "rule_set_version": regime.rule_set_version,
        "engine_version": regime.engine_version,
        "simulation_id": str(regime.id),
        "legal_notice": LEGAL_NOTICE,
    }


def _format_cnpj(cnpj: str) -> str:
    if len(cnpj) != 14:
        return cnpj
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


def render_html(context: dict[str, Any]) -> str:
    return _env.get_template("report.html.j2").render(**context)


def check_resource(url: str) -> None:
    """Só imagens embutidas (data:). Nenhum acesso à rede ou ao disco a partir do HTML."""
    if not url.startswith("data:"):
        raise ReportError("recurso externo bloqueado no relatório")


def html_to_pdf(html: str) -> bytes:  # pragma: no cover - depende das bibliotecas do sistema
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    class DataOnlyFetcher(URLFetcher):  # type: ignore[misc]
        def fetch(self, url: str, headers: Any = None) -> Any:
            check_resource(url)
            return super().fetch(url, headers)

    fetcher = DataOnlyFetcher(allowed_protocols={"data"}, allow_redirects=False, timeout=5)
    pdf: bytes = HTML(string=html, url_fetcher=fetcher).write_pdf()
    return pdf


_renderer = html_to_pdf


def set_renderer(fn: Any) -> None:
    """Troca o conversor HTML → PDF (testes em máquinas sem as bibliotecas do WeasyPrint)."""
    global _renderer
    _renderer = fn


def enqueue_report(report: Report, firm_id: uuid.UUID) -> None:
    enqueue(
        "generate_report",
        report_id=str(report.id),
        firm_id=str(firm_id),
        company_id=str(report.company_id),
    )


@task("generate_report")
def generate_report(report_id: str, firm_id: str, company_id: str) -> None:
    rid, fid, cid = uuid.UUID(report_id), uuid.UUID(firm_id), uuid.UUID(company_id)
    try:
        with scoped_session(firm_ids=[fid], company_ids=[cid]) as db:
            report = db.get(Report, rid)
            if report is None:
                log.warning("reports.not_found", report_id=report_id)
                return
            html = render_html(build_context(db, report))
            pdf = _renderer(html)
            get_storage().put(report.storage_key, pdf, "application/pdf")
            report.status = "ready"
            report.error = None
            audit.record(
                db,
                "report.generate",
                firm_id=fid,
                company_id=cid,
                target_type="report",
                target_id=rid,
                metadata={"bytes": len(pdf)},
            )
        log.info("reports.ready", report_id=report_id)
    except Exception as exc:
        log.warning("reports.failed", report_id=report_id, error=type(exc).__name__)
        if not isinstance(exc, ReportError):
            import sentry_sdk

            sentry_sdk.capture_exception(exc)  # sem efeito quando o Sentry não está configurado
        with scoped_session(firm_ids=[fid], company_ids=[cid]) as db:
            report = db.get(Report, rid)
            if report is not None:
                report.status = "failed"
                report.error = (
                    str(exc)[:300]
                    if isinstance(exc, ReportError)
                    else "falha ao gerar o PDF; tente novamente"
                )
