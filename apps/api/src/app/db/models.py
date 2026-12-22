"""Modelos ORM (SPEC §7.2). O esquema real, com RLS, é criado pelas migrações Alembic.

Tabelas além da SPEC (ADR-011): refresh_token, ingestion_batch, portfolio_run, ai_usage e
colunas de bloqueio de login em app_user.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Json = dict[str, Any]


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {Json: JSONB}


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _money(nullable: bool = True) -> Mapped[Decimal]:
    return mapped_column(Numeric(15, 2), nullable=nullable)


class AccountingFirm(Base):
    __tablename__ = "accounting_firm"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    cnpj: Mapped[str | None] = mapped_column(String(14), unique=True)
    branding: Mapped[Json] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
    plan: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'demo'"))
    created_at: Mapped[datetime] = _created()


class Company(Base):
    __tablename__ = "company"
    __table_args__ = (UniqueConstraint("firm_id", "cnpj"),)
    id: Mapped[uuid.UUID] = _id()
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_firm.id"), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    legal_name: Mapped[str] = mapped_column(Text, nullable=False)
    trade_name: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    city_ibge_code: Mapped[str | None] = mapped_column(String(7))
    tax_regime: Mapped[str] = mapped_column(Text, nullable=False)
    cbs_ibs_option: Mapped[str | None] = mapped_column(Text)
    main_activity_cnae: Mapped[str | None] = mapped_column(String(7))
    sector_profile: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = _created()


class AppUser(Base):
    __tablename__ = "app_user"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(Text)
    is_platform_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "membership"
    __table_args__ = (CheckConstraint("firm_id IS NOT NULL OR company_id IS NOT NULL"),)
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    firm_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_firm.id"))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("company.id"))
    role: Mapped[str] = mapped_column(Text, nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_token"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()


class IngestionBatch(Base):
    __tablename__ = "ingestion_batch"
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_keys: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    processed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    succeeded: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    duplicates: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    errors: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FiscalDocument(Base):
    __tablename__ = "fiscal_document"
    __table_args__ = (UniqueConstraint("company_id", "access_key"),)
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingestion_batch.id"))
    access_key: Mapped[str] = mapped_column(String(44), nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    issuer_cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    issuer_name: Mapped[str | None] = mapped_column(Text)
    issuer_regime: Mapped[str | None] = mapped_column(Text)
    recipient_cnpj: Mapped[str | None] = mapped_column(String(14))
    recipient_name: Mapped[str | None] = mapped_column(Text)
    total_amount: Mapped[Decimal] = _money(nullable=False)
    cbs_amount: Mapped[Decimal | None] = _money()
    ibs_state_amount: Mapped[Decimal | None] = _money()
    ibs_city_amount: Mapped[Decimal | None] = _money()
    has_tax_group: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    raw_storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    parse_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()
    items: Mapped[list["FiscalDocumentItem"]] = relationship(
        back_populates="document", order_by="FiscalDocumentItem.item_number", lazy="selectin"
    )


class FiscalDocumentItem(Base):
    __tablename__ = "fiscal_document_item"
    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fiscal_document.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    item_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    ncm: Mapped[str | None] = mapped_column(Text)
    nbs: Mapped[str | None] = mapped_column(Text)
    cfop: Mapped[str | None] = mapped_column(String(4))
    c_class_trib: Mapped[str | None] = mapped_column(Text)
    cst_ibs_cbs: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(15, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(15, 6), nullable=False)
    gross_amount: Mapped[Decimal] = _money(nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, server_default="0"
    )
    cbs_base: Mapped[Decimal | None] = _money()
    cbs_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    cbs_amount: Mapped[Decimal | None] = _money()
    ibs_base: Mapped[Decimal | None] = _money()
    ibs_state_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    ibs_city_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    ibs_amount: Mapped[Decimal | None] = _money()
    document: Mapped[FiscalDocument] = relationship(back_populates="items")


class ValidationIssue(Base):
    __tablename__ = "validation_issue"
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fiscal_document.id", ondelete="CASCADE")
    )
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fiscal_document_item.id", ondelete="CASCADE")
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Json] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    created_at: Mapped[datetime] = _created()


class TaxRuleSet(Base):
    __tablename__ = "tax_rule_set"
    id: Mapped[uuid.UUID] = _id()
    version: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    rules: Mapped[list["TaxRuleRow"]] = relationship(
        lazy="selectin", order_by="TaxRuleRow.position"
    )


class TaxRuleRow(Base):
    __tablename__ = "tax_rule"
    id: Mapped[uuid.UUID] = _id()
    rule_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_rule_set.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    code: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")
    criteria: Mapped[Json] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
    parameters: Mapped[Json] = mapped_column(JSONB, nullable=False)


class Simulation(Base):
    __tablename__ = "simulation"
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    input: Mapped[Json] = mapped_column(JSONB, nullable=False)
    output: Mapped[Json] = mapped_column(JSONB, nullable=False)
    rule_set_version: Mapped[str] = mapped_column(Text, nullable=False)
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _created()


class PortfolioRun(Base):
    __tablename__ = "portfolio_run"
    id: Mapped[uuid.UUID] = _id()
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_firm.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    input: Mapped[Json] = mapped_column(JSONB, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    result: Mapped[Json] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(Base):
    __tablename__ = "report"
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    simulation_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _created()


class AiExplanation(Base):
    __tablename__ = "ai_explanation"
    __table_args__ = (UniqueConstraint("company_id", "cache_key"),)
    id: Mapped[uuid.UUID] = _id()
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"), nullable=False)
    cache_key: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ai'"))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class AiUsage(Base):
    __tablename__ = "ai_usage"
    __table_args__ = (UniqueConstraint("firm_id", "month"),)
    id: Mapped[uuid.UUID] = _id()
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_firm.id"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")


class AuditLog(Base):
    __tablename__ = "audit_log"
    # Sem RETURNING: com RLS, linhas devolvidas também passam pela política de leitura.
    __table_args__ = {"implicit_returning": False}  # noqa: RUF012
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    firm_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[Json] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'")
    )
    ip_address: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = _created()
