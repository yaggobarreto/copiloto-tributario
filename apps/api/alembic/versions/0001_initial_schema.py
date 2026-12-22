"""Esquema inicial (SPEC §7.2) com Row-Level Security (SPEC §7.3) e permissões do app.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;

-- Funções auxiliares de contexto (lidas pelas políticas de RLS)
CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;
CREATE FUNCTION app_firm_ids() RETURNS uuid[] LANGUAGE sql STABLE AS $$
    SELECT coalesce(string_to_array(nullif(current_setting('app.firm_ids', true), ''), ',')::uuid[],
                    '{}'::uuid[]) $$;
CREATE FUNCTION app_company_ids() RETURNS uuid[] LANGUAGE sql STABLE AS $$
    SELECT coalesce(string_to_array(nullif(current_setting('app.company_ids', true), ''), ',')::uuid[],
                    '{}'::uuid[]) $$;

CREATE TABLE accounting_firm (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,
    cnpj            CHAR(14) UNIQUE,
    branding        JSONB NOT NULL DEFAULT '{}',
    plan            TEXT NOT NULL DEFAULT 'demo',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE company (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id             UUID NOT NULL REFERENCES accounting_firm(id),
    cnpj                CHAR(14) NOT NULL,
    legal_name          TEXT NOT NULL,
    trade_name          TEXT,
    state               CHAR(2) NOT NULL,
    city_ibge_code      CHAR(7),
    tax_regime          TEXT NOT NULL CHECK (tax_regime IN ('simples', 'presumido', 'real')),
    cbs_ibs_option      TEXT CHECK (cbs_ibs_option IN ('simples_padrao', 'simples_hibrido', 'regular')),
    main_activity_cnae  CHAR(7),
    sector_profile      TEXT,
    is_synthetic        BOOLEAN NOT NULL DEFAULT false,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (firm_id, cnpj)
);

CREATE TABLE app_user (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email               CITEXT UNIQUE NOT NULL,
    password_hash       TEXT NOT NULL,
    full_name           TEXT NOT NULL,
    phone_e164          TEXT,
    is_platform_admin   BOOLEAN NOT NULL DEFAULT false,
    failed_login_count  INT NOT NULL DEFAULT 0,
    locked_until        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE membership (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES app_user(id),
    firm_id     UUID REFERENCES accounting_firm(id),
    company_id  UUID REFERENCES company(id),
    role        TEXT NOT NULL CHECK (role IN ('firm_admin', 'firm_analyst', 'business_owner')),
    CHECK (firm_id IS NOT NULL OR company_id IS NOT NULL)
);

CREATE TABLE refresh_token (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES app_user(id),
    token_hash      TEXT UNIQUE NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    revoked_at      TIMESTAMPTZ,
    replaced_by_id  UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ingestion_batch (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id          UUID NOT NULL REFERENCES company(id),
    status              TEXT NOT NULL DEFAULT 'pending',
    original_filename   TEXT NOT NULL,
    storage_keys        TEXT[] NOT NULL,
    total_files         INT NOT NULL DEFAULT 0,
    processed           INT NOT NULL DEFAULT 0,
    succeeded           INT NOT NULL DEFAULT 0,
    duplicates          INT NOT NULL DEFAULT 0,
    failed              INT NOT NULL DEFAULT 0,
    errors              JSONB NOT NULL DEFAULT '[]',
    created_by          UUID REFERENCES app_user(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at         TIMESTAMPTZ
);

CREATE TABLE fiscal_document (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id          UUID NOT NULL REFERENCES company(id),
    batch_id            UUID REFERENCES ingestion_batch(id),
    access_key          CHAR(44) NOT NULL,
    doc_type            TEXT NOT NULL,
    direction           TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    issue_date          DATE NOT NULL,
    issuer_cnpj         CHAR(14) NOT NULL,
    issuer_name         TEXT,
    issuer_regime       TEXT,
    recipient_cnpj      CHAR(14),
    recipient_name      TEXT,
    total_amount        NUMERIC(15,2) NOT NULL,
    cbs_amount          NUMERIC(15,2),
    ibs_state_amount    NUMERIC(15,2),
    ibs_city_amount     NUMERIC(15,2),
    has_tax_group       BOOLEAN NOT NULL DEFAULT true,
    raw_storage_key     TEXT NOT NULL,
    parse_version       TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (company_id, access_key)
);

CREATE TABLE fiscal_document_item (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES fiscal_document(id) ON DELETE CASCADE,
    company_id      UUID NOT NULL REFERENCES company(id),
    item_number     INT NOT NULL,
    description     TEXT NOT NULL,
    ncm             TEXT,            -- TEXT (não CHAR(8)) para guardar NCM inválido e apontar VAL-006
    nbs             TEXT,
    cfop            CHAR(4),
    c_class_trib    TEXT,
    cst_ibs_cbs     TEXT,
    quantity        NUMERIC(15,4) NOT NULL,
    unit_price      NUMERIC(15,6) NOT NULL,
    gross_amount    NUMERIC(15,2) NOT NULL,
    discount_amount NUMERIC(15,2) NOT NULL DEFAULT 0,
    cbs_base        NUMERIC(15,2),
    cbs_rate        NUMERIC(7,4),
    cbs_amount      NUMERIC(15,2),
    ibs_base        NUMERIC(15,2),
    ibs_state_rate  NUMERIC(7,4),
    ibs_city_rate   NUMERIC(7,4),
    ibs_amount      NUMERIC(15,2)
);

CREATE TABLE validation_issue (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    document_id     UUID REFERENCES fiscal_document(id) ON DELETE CASCADE,
    item_id         UUID REFERENCES fiscal_document_item(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    severity        TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    message         TEXT NOT NULL,
    details         JSONB NOT NULL DEFAULT '{}',
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'resolved')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE tax_rule_set (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version         TEXT UNIQUE NOT NULL,
    description     TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('draft', 'published', 'retired')),
    published_at    TIMESTAMPTZ,
    source_notes    TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE tax_rule (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_set_id     UUID NOT NULL REFERENCES tax_rule_set(id),
    position        INT NOT NULL DEFAULT 0,
    code            TEXT NOT NULL,
    kind            TEXT NOT NULL,
    valid_from      DATE NOT NULL,
    valid_to        DATE,
    priority        INT NOT NULL DEFAULT 100,
    criteria        JSONB NOT NULL DEFAULT '{}',
    parameters      JSONB NOT NULL,
    UNIQUE (rule_set_id, code, valid_from, criteria)
);

CREATE TABLE simulation (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id          UUID NOT NULL REFERENCES company(id),
    kind                TEXT NOT NULL,
    input               JSONB NOT NULL,
    output              JSONB NOT NULL,
    rule_set_version    TEXT NOT NULL,
    engine_version      TEXT NOT NULL,
    created_by          UUID REFERENCES app_user(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE portfolio_run (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id         UUID NOT NULL REFERENCES accounting_firm(id),
    status          TEXT NOT NULL DEFAULT 'pending',
    input           JSONB NOT NULL,
    total           INT NOT NULL DEFAULT 0,
    done            INT NOT NULL DEFAULT 0,
    failed          INT NOT NULL DEFAULT 0,
    result          JSONB NOT NULL DEFAULT '{}',
    created_by      UUID REFERENCES app_user(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ
);

CREATE TABLE report (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    simulation_ids  UUID[] NOT NULL,
    storage_key     TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
    error           TEXT,
    created_by      UUID REFERENCES app_user(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ai_explanation (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    cache_key       TEXT NOT NULL,
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    content         TEXT NOT NULL,
    source          TEXT NOT NULL DEFAULT 'ai',
    input_tokens    INT,
    output_tokens   INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (company_id, cache_key)
);

CREATE TABLE ai_usage (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id         UUID NOT NULL REFERENCES accounting_firm(id),
    month           CHAR(7) NOT NULL,
    input_tokens    BIGINT NOT NULL DEFAULT 0,
    output_tokens   BIGINT NOT NULL DEFAULT 0,
    UNIQUE (firm_id, month)
);

CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    actor_user_id   UUID,
    firm_id         UUID,
    company_id      UUID,
    action          TEXT NOT NULL,
    target_type     TEXT,
    target_id       TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}',
    ip_address      INET,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Índices mínimos (SPEC §7.2) e de apoio
CREATE INDEX ix_fiscal_document_company_date ON fiscal_document (company_id, issue_date);
CREATE INDEX ix_fiscal_document_item_document ON fiscal_document_item (document_id);
CREATE INDEX ix_fiscal_document_item_company_ncm ON fiscal_document_item (company_id, ncm);
CREATE INDEX ix_validation_issue_company_status ON validation_issue (company_id, status);
CREATE INDEX ix_simulation_company_created ON simulation (company_id, created_at DESC);
CREATE INDEX ix_tax_rule_lookup ON tax_rule (rule_set_id, code, valid_from);
CREATE INDEX ix_membership_user ON membership (user_id);
CREATE INDEX ix_company_firm ON company (firm_id);
CREATE INDEX ix_refresh_token_user ON refresh_token (user_id);
CREATE INDEX ix_validation_issue_document ON validation_issue (document_id);
"""

# Tabelas isoladas por empresa (company_id = ANY(app_company_ids()))
COMPANY_TABLES = (
    "fiscal_document",
    "fiscal_document_item",
    "validation_issue",
    "simulation",
    "report",
    "ai_explanation",
    "ingestion_batch",
)

POLICIES = """
ALTER TABLE accounting_firm ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_firm FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON accounting_firm
    USING (id = ANY (app_firm_ids())
           OR id IN (SELECT c.firm_id FROM company c WHERE c.id = ANY (app_company_ids())))
    WITH CHECK (id = ANY (app_firm_ids()));

ALTER TABLE company ENABLE ROW LEVEL SECURITY;
ALTER TABLE company FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON company
    USING (firm_id = ANY (app_firm_ids()) OR id = ANY (app_company_ids()))
    WITH CHECK (firm_id = ANY (app_firm_ids()));

ALTER TABLE membership ENABLE ROW LEVEL SECURITY;
ALTER TABLE membership FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON membership
    USING (user_id = app_user_id() OR firm_id = ANY (app_firm_ids())
           OR company_id = ANY (app_company_ids()))
    WITH CHECK (firm_id = ANY (app_firm_ids()) OR company_id = ANY (app_company_ids()));

ALTER TABLE portfolio_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE portfolio_run FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON portfolio_run
    USING (firm_id = ANY (app_firm_ids()))
    WITH CHECK (firm_id = ANY (app_firm_ids()));

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;
CREATE POLICY audit_read ON audit_log FOR SELECT
    USING (firm_id = ANY (app_firm_ids()) OR company_id = ANY (app_company_ids()));
CREATE POLICY audit_insert ON audit_log FOR INSERT WITH CHECK (true);
"""

COMPANY_POLICY = """
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON {t}
    USING (company_id = ANY (app_company_ids()))
    WITH CHECK (company_id = ANY (app_company_ids()));
"""


def _app_role() -> str:
    role = os.environ.get("APP_DB_USER", "app_user")
    if not role.replace("_", "").isalnum():
        raise ValueError(f"nome de role inválido: {role}")
    return role


def upgrade() -> None:
    op.execute(SCHEMA)
    op.execute(POLICIES)
    for table in COMPANY_TABLES:
        op.execute(COMPANY_POLICY.format(t=table))
    role = _app_role()
    op.execute(f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                GRANT USAGE ON SCHEMA public TO {role};
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role};
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role};
                GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {role};
                -- Auditoria é somente inserção e leitura para a aplicação.
                REVOKE UPDATE, DELETE ON audit_log FROM {role};
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE IF EXISTS audit_log, ai_usage, ai_explanation, report, portfolio_run, simulation,
            tax_rule, tax_rule_set, validation_issue, fiscal_document_item, fiscal_document,
            ingestion_batch, refresh_token, membership, app_user, company, accounting_firm CASCADE;
        DROP FUNCTION IF EXISTS app_user_id(), app_firm_ids(), app_company_ids();
    """)
