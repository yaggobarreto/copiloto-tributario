"""Popula a demo: escritório fictício, 25 empresas sintéticas e 6 meses de notas.

Uso (com o PostgreSQL do docker compose no ar):
    uv run python scripts/seed_demo.py            # cria a demo se ainda não existir
    uv run python scripts/seed_demo.py --reset    # apaga a demo e recria

O que faz:
1. aplica as migrações (usuário dono do banco);
2. grava o conjunto de regras seed (EXEMPLO) no banco;
3. gera a carteira com o gerador sintético, em meses já encerrados (a VAL-010 sinaliza
   notas com data futura), e cria escritório, empresas e usuários de demonstração;
4. importa as notas pelo mesmo serviço de ingestão da API (com RLS);
5. roda a simulação da carteira com projeção para 2027-01-01.

Todos os dados são SINTÉTICOS.
"""

import argparse
import base64
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.models import AccountingFirm, AppUser, Company, Membership, TaxRuleSet  # noqa: E402
from app.db.session import scoped_session  # noqa: E402
from app.modules.ingestion.safe_io import ExtractedFile  # noqa: E402
from app.modules.ingestion.service import create_batch, ingest_batch  # noqa: E402
from app.modules.rules import seed_rule_sets, store_rule_set  # noqa: E402
from app.modules.simulation.service import create_portfolio_run, portfolio_run  # noqa: E402
from app.modules.validation.catalog import today_br  # noqa: E402
from synthetic_data.generator import CompanyDataset, YearMonth, generate_portfolio  # noqa: E402
from synthetic_data.output import render_document  # noqa: E402

DEMO_FIRM_NAME_SUFFIX = " (DEMO)"
# Logotipo fictício do escritório de demonstração (montanhas e sol), sem relação com marcas reais.
DEMO_LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="72" viewBox="0 0 240 72">'
    '<rect width="72" height="72" rx="14" fill="#111111"/>'
    '<circle cx="50" cy="22" r="8" fill="#FFFFFF"/>'
    '<path d="M8 60 L28 30 L40 46 L48 36 L64 60 Z" fill="#FFFFFF"/>'
    '<text x="86" y="46" font-family="DejaVu Sans, Arial, sans-serif" font-size="30" '
    'font-weight="700" fill="#111111">Mirante</text></svg>'
)
OWNER_EMAIL = "empresario@copiloto.dev"
SEED = 7
COMPANIES = 25
MONTHS = 6


def migrate(url: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "apps" / "api" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "apps" / "api" / "alembic"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")


def start_month(today: date) -> YearMonth:
    """Seis meses completos terminando no mês anterior ao atual."""
    index = today.year * 12 + today.month - 1 - MONTHS
    return YearMonth(index // 12, index % 12 + 1)


def reset(owner: Session, demo_email: str) -> None:
    firm_ids = [
        row[0]
        for row in owner.execute(
            text(
                "SELECT DISTINCT m.firm_id FROM membership m JOIN app_user u ON u.id = m.user_id "
                "WHERE u.email = :e AND m.firm_id IS NOT NULL"
            ),
            {"e": demo_email},
        )
    ]
    for fid in firm_ids:
        params = {"f": fid}
        company = "SELECT id FROM company WHERE firm_id = :f"
        for table in (
            "ai_explanation",
            "report",
            "simulation",
            "validation_issue",
            "fiscal_document_item",
            "fiscal_document",
            "ingestion_batch",
        ):
            owner.execute(
                text(f"DELETE FROM {table} WHERE company_id IN ({company})"),  # noqa: S608
                params,
            )
        owner.execute(
            text(f"DELETE FROM membership WHERE company_id IN ({company})"),  # noqa: S608
            params,
        )
        owner.execute(text("DELETE FROM membership WHERE firm_id = :f"), params)
        owner.execute(text("DELETE FROM portfolio_run WHERE firm_id = :f"), params)
        owner.execute(text("DELETE FROM ai_usage WHERE firm_id = :f"), params)
        owner.execute(text("DELETE FROM company WHERE firm_id = :f"), params)
        owner.execute(text("DELETE FROM accounting_firm WHERE id = :f"), params)
    owner.execute(
        text(
            "DELETE FROM refresh_token WHERE user_id IN "
            "(SELECT id FROM app_user WHERE email IN (:a, :b))"
        ),
        {"a": demo_email, "b": OWNER_EMAIL},
    )
    owner.execute(
        text("DELETE FROM app_user WHERE email IN (:a, :b)"), {"a": demo_email, "b": OWNER_EMAIL}
    )


def ingest(
    firm_id: uuid.UUID, company_id: uuid.UUID, ds: CompanyDataset, user_id: uuid.UUID
) -> int:
    files = [
        ExtractedFile(f"{d.access_key}.xml", render_document(d).encode()) for d in ds.documents
    ]
    with scoped_session(firm_ids=[firm_id], company_ids=[company_id]) as db:
        company = db.get(Company, company_id)
        if company is None:
            raise RuntimeError("empresa não encontrada")
        batch = create_batch(db, company, files, original_filename="demo.zip", user_id=user_id)
        batch_id = batch.id
    ingest_batch(str(batch_id), str(company_id))
    return len(files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="apaga a demo existente e recria")
    parser.add_argument("--companies", type=int, default=COMPANIES)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    settings = get_settings()
    started = time.perf_counter()
    print("1/5 Aplicando migrações...")
    migrate(settings.database_migration_url)

    owner_engine = create_engine(settings.database_migration_url)
    demo_email = settings.demo_email
    password = settings.demo_password.get_secret_value()
    with Session(owner_engine) as owner, owner.begin():
        exists = owner.scalar(select(AppUser.id).where(AppUser.email == demo_email))
        if exists and not args.reset:
            print(f"A demo já existe ({demo_email}). Use --reset para recriar.")
            return 0
        if exists:
            print("   Removendo a demo anterior...")
            reset(owner, demo_email)

        print("2/5 Conjunto de regras...")
        if not owner.scalar(
            select(TaxRuleSet.id).where(TaxRuleSet.version == settings.rule_set_version)
        ):
            seed = seed_rule_sets().get(settings.rule_set_version)
            if seed is not None:
                store_rule_set(owner, seed)

        start = start_month(today_br())
        print(f"3/5 Gerando {args.companies} empresas, {MONTHS} meses a partir de {start}...")
        portfolio = generate_portfolio(
            args.companies,
            seed=SEED,
            start=start,
            months=MONTHS,
            profiles=[
                "padaria",
                "oficina_mecanica",
                "clinica_odontologica",
                "distribuidora",
                "software_house",
            ],
        )
        firm = AccountingFirm(
            name=f"{portfolio.firm.trade_name} Contabilidade{DEMO_FIRM_NAME_SUFFIX}",
            cnpj=portfolio.firm.cnpj,
            branding={
                "primary_color": "#FFC20E",
                "logo_url": "data:image/svg+xml;base64,"
                + base64.b64encode(DEMO_LOGO_SVG.encode()).decode(),
                "report_footer": "Escritório fictício para demonstração. Dados sintéticos.",
            },
            plan="demo",
        )
        owner.add(firm)
        owner.flush()
        user = AppUser(
            email=demo_email,
            password_hash=hash_password(password),
            full_name="Contador Demo",
        )
        biz = AppUser(
            email=OWNER_EMAIL, password_hash=hash_password(password), full_name="Empresária Demo"
        )
        owner.add_all([user, biz])
        owner.flush()
        owner.add(Membership(user_id=user.id, firm_id=firm.id, role="firm_admin"))
        companies: list[tuple[uuid.UUID, CompanyDataset]] = []
        for ds in portfolio.datasets:
            c = ds.company.to_dict()
            row = Company(
                firm_id=firm.id,
                cnpj=str(c["cnpj"]),
                legal_name=str(c["legal_name"]),
                trade_name=str(c["trade_name"]),
                state=str(c["state"]),
                city_ibge_code=str(c["city_ibge_code"]),
                tax_regime=str(c["tax_regime"]),
                cbs_ibs_option=None if len(companies) % 4 == 1 else str(c["cbs_ibs_option"]),
                main_activity_cnae=str(c["main_activity_cnae"]),
                sector_profile=str(c["sector_profile"]),
                is_synthetic=True,
            )
            owner.add(row)
            owner.flush()
            companies.append((row.id, ds))
        owner.add(Membership(user_id=biz.id, company_id=companies[0][0], role="business_owner"))
        firm_id, user_id = firm.id, user.id

    total_docs = sum(len(ds.documents) for _, ds in companies)
    print(f"4/5 Importando {total_docs} notas ({args.workers} em paralelo)...")
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(ingest, firm_id, cid, ds, user_id) for cid, ds in companies]
        for future in futures:
            done += future.result()
            print(f"   {done}/{total_docs}", end="\r", flush=True)
    print()

    print("5/5 Simulando a carteira (regras projetadas para 2027-01-01)...")
    last = start.plus(MONTHS - 1)
    end_month = last.plus(1)
    period_end = date(end_month.year, end_month.month, 1).toordinal() - 1
    run_input = {
        "period_start": date(start.year, start.month, 1).isoformat(),
        "period_end": date.fromordinal(period_end).isoformat(),
        "projection_date": "2027-01-01",
    }
    with scoped_session(firm_ids=[firm_id]) as db:
        run = create_portfolio_run(db, firm_id, run_input, user_id)
        run_id = run.id
    portfolio_run(str(run_id), str(firm_id), str(user_id))

    print(f"Pronto em {time.perf_counter() - started:.0f} s.")
    print(f"  Contador:   {demo_email} / {password}")
    print(f"  Empresária: {OWNER_EMAIL} / {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
