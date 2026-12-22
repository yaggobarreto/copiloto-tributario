"""Infraestrutura de testes de integração da API.

Cria um banco `copiloto_test` limpo, aplica as migrações com o usuário dono e roda a API com o
usuário restrito da aplicação (sem BYPASSRLS), como em produção. Sem PostgreSQL disponível, os
testes que dependem dele são pulados (no CI, REQUIRE_DB=1 transforma isso em falha).
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from tests_api_helpers import PASSWORD, World

ADMIN_URL = os.environ.get(
    "TEST_DB_ADMIN_URL", "postgresql+psycopg://owner:owner_dev_password@localhost:5434/postgres"
)
TEST_DB = "copiloto_test"
APP_ROLE = os.environ.get("APP_DB_USER", "app_user")
APP_PASSWORD = os.environ.get("APP_DB_PASSWORD", "app_dev_password")
_admin = make_url(ADMIN_URL)
OWNER_URL = _admin.set(database=TEST_DB).render_as_string(hide_password=False)
APP_URL = _admin.set(database=TEST_DB, username=APP_ROLE, password=APP_PASSWORD).render_as_string(
    hide_password=False
)
STORAGE_DIR = tempfile.mkdtemp(prefix="copiloto-test-storage-")

os.environ.update(
    {
        "APP_ENV": "test",
        "APP_SECRET_KEY": "test-secret-key-with-enough-length-0123456789",
        "DATABASE_URL": APP_URL,
        "DATABASE_MIGRATION_URL": OWNER_URL,
        "TASKS_INLINE": "true",
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_PATH": STORAGE_DIR,
        "AI_API_KEY": "",
        "DEMO_MODE": "true",
        "LOGIN_RATE_LIMIT_PER_MINUTE": "1000",
    }
)


def _database_available() -> bool:
    try:
        engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except Exception:
        return False


DB_AVAILABLE = _database_available()
if not DB_AVAILABLE and os.environ.get("REQUIRE_DB") == "1":
    raise RuntimeError(f"PostgreSQL indisponível em {ADMIN_URL} e REQUIRE_DB=1")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if DB_AVAILABLE:
        return
    skip = pytest.mark.skip(reason="PostgreSQL indisponível (suba com docker compose up -d)")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "db: teste que precisa de PostgreSQL")


@pytest.fixture(scope="session")
def database() -> Iterator[Engine]:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        conn.execute(
            text(
                f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') "
                f"THEN CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}' NOBYPASSRLS; "
                "END IF; END $$"
            )
        )
    admin.dispose()

    from alembic import command
    from alembic.config import Config

    from app.config import get_settings

    get_settings.cache_clear()
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.attributes["url"] = OWNER_URL
    command.upgrade(cfg, "head")

    owner = create_engine(OWNER_URL)
    yield owner
    owner.dispose()


TABLES = (
    "audit_log, ai_usage, ai_explanation, report, portfolio_run, simulation, tax_rule, "
    "tax_rule_set, validation_issue, fiscal_document_item, fiscal_document, ingestion_batch, "
    "refresh_token, membership, app_user, company, accounting_firm"
)


def _insert(session: Session, table: str, **values: Any) -> uuid.UUID:
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    return uuid.UUID(
        str(
            session.execute(
                text(f"INSERT INTO {table} ({cols}) VALUES ({params}) RETURNING id"), values
            ).scalar_one()
        )
    )


@pytest.fixture
def owner_session(database: Engine) -> Iterator[Session]:
    with Session(database) as session:
        yield session


@pytest.fixture
def world(database: Engine) -> Iterator[World]:
    from app.core.security import hash_password
    from app.modules.tenancy.auth import login_limiter

    login_limiter().reset()
    pw = hash_password(PASSWORD)
    with Session(database) as s, s.begin():
        firm_a = _insert(s, "accounting_firm", name="Escritório A", cnpj="11222333000181")
        firm_b = _insert(s, "accounting_firm", name="Escritório B")
        a1 = _insert(
            s,
            "company",
            firm_id=firm_a,
            cnpj="11444777000161",
            legal_name="Alfa Ltda",
            state="SP",
            tax_regime="simples",
            sector_profile="comercio",
        )
        a2 = _insert(
            s,
            "company",
            firm_id=firm_a,
            cnpj="12345678000195",
            legal_name="Beta Ltda",
            state="SP",
            tax_regime="real",
            cbs_ibs_option="regular",
        )
        b1 = _insert(
            s,
            "company",
            firm_id=firm_b,
            cnpj="11444777000161",
            legal_name="Gama Ltda",
            state="RJ",
            tax_regime="presumido",
            cbs_ibs_option="regular",
        )
        users = {}
        for key, platform in (
            ("admin_a", False),
            ("analyst_a", False),
            ("owner_a1", False),
            ("admin_b", False),
            ("platform", True),
        ):
            email = f"{key}@teste.dev"
            users[key] = email
            _insert(
                s,
                "app_user",
                email=email,
                password_hash=pw,
                full_name=key,
                is_platform_admin=platform,
            )

        def uid(key: str) -> uuid.UUID:
            return uuid.UUID(
                str(
                    s.execute(
                        text("SELECT id FROM app_user WHERE email=:e"), {"e": users[key]}
                    ).scalar_one()
                )
            )

        _insert(s, "membership", user_id=uid("admin_a"), firm_id=firm_a, role="firm_admin")
        _insert(s, "membership", user_id=uid("analyst_a"), firm_id=firm_a, role="firm_analyst")
        _insert(s, "membership", user_id=uid("owner_a1"), company_id=a1, role="business_owner")
        _insert(s, "membership", user_id=uid("admin_b"), firm_id=firm_b, role="firm_admin")
        _insert(s, "membership", user_id=uid("platform"), firm_id=firm_a, role="firm_admin")
    yield World(
        firm_a,
        firm_b,
        a1,
        a2,
        b1,
        users["admin_a"],
        users["analyst_a"],
        users["owner_a1"],
        users["admin_b"],
        users["platform"],
    )
    with database.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client(database: Engine) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
