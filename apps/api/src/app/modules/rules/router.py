"""Conjuntos de regras: consulta do ativo e administração (SPEC §8.7 e §14).

Conjuntos publicados nunca são editados: correção = novo conjunto (nova versão).
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.config import get_settings
from app.core.deps import TenantDep
from app.core.errors import AppError, not_found
from app.db.models import TaxRuleSet
from app.modules import audit
from app.modules.rules import rule_set_from_row, seed_rule_sets, store_rule_set
from tax_engine import Engine, RuleSet, RuleSetError

router = APIRouter(tags=["rules"])


class RuleSetSummary(BaseModel):
    id: uuid.UUID | None
    version: str
    description: str
    status: str
    source: str
    published_at: datetime | None = None
    source_notes: str | None = None
    rules: int
    active: bool


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    kind: str
    valid_from: date
    valid_to: date | None
    priority: int
    criteria: dict[str, Any]
    parameters: dict[str, Any]


class RuleSetDetail(RuleSetSummary):
    rule_list: list[RuleOut]


class RuleSetCreate(BaseModel):
    rule_set: dict[str, Any] = Field(description="version, description, source_notes")
    rules: list[dict[str, Any]]


class SeedImport(BaseModel):
    version: str


def _summary(row: TaxRuleSet) -> RuleSetSummary:
    return RuleSetSummary(
        id=row.id,
        version=row.version,
        description=row.description,
        status=row.status,
        source="database",
        published_at=row.published_at,
        source_notes=row.source_notes,
        rules=len(row.rules),
        active=row.version == get_settings().rule_set_version,
    )


def _seed_summary(rs: RuleSet) -> RuleSetSummary:
    return RuleSetSummary(
        id=None,
        version=rs.version,
        description=rs.meta.description,
        status=rs.meta.status,
        source="seed",
        source_notes=rs.meta.source_notes,
        rules=len(rs.rules),
        active=rs.version == get_settings().rule_set_version,
    )


@router.get("/rule-sets/active", response_model=RuleSetSummary)
def active_rule_set(t: TenantDep) -> RuleSetSummary:
    version = get_settings().rule_set_version
    row = t.db.scalars(select(TaxRuleSet).where(TaxRuleSet.version == version)).first()
    if row is not None:
        return _summary(row)
    seed = seed_rule_sets().get(version)
    if seed is None:
        raise not_found("conjunto de regras ativo")
    return _seed_summary(seed)


@router.get("/admin/rule-sets", response_model=list[RuleSetSummary])
def list_rule_sets(t: TenantDep) -> list[RuleSetSummary]:
    t.require_platform_admin()
    rows = t.db.scalars(select(TaxRuleSet).order_by(TaxRuleSet.created_at.desc())).all()
    out = [_summary(r) for r in rows]
    stored = {r.version for r in rows}
    out += [_seed_summary(s) for v, s in seed_rule_sets().items() if v not in stored]
    return out


@router.get("/admin/rule-sets/{rule_set_id}", response_model=RuleSetDetail)
def get_rule_set(rule_set_id: uuid.UUID, t: TenantDep) -> RuleSetDetail:
    t.require_platform_admin()
    row = t.db.get(TaxRuleSet, rule_set_id)
    if row is None:
        raise not_found("conjunto de regras")
    return RuleSetDetail(
        **_summary(row).model_dump(), rule_list=[RuleOut.model_validate(r) for r in row.rules]
    )


def _ensure_new_version(t: TenantDep, version: str) -> None:
    if t.db.scalars(select(TaxRuleSet.id).where(TaxRuleSet.version == version)).first():
        raise AppError(409, "conflict", f"a versão {version} já existe")


@router.post("/admin/rule-sets", response_model=RuleSetSummary, status_code=201)
def create_draft(body: RuleSetCreate, t: TenantDep) -> RuleSetSummary:
    t.require_platform_admin()
    meta = {**body.rule_set, "status": "draft"}
    try:
        rule_set = RuleSet.from_dict({"rule_set": meta, "rules": body.rules})
    except RuleSetError as exc:
        raise AppError(422, "invalid_rule_set", str(exc)[:2000]) from exc
    _ensure_new_version(t, rule_set.version)
    row = store_rule_set(t.db, rule_set)
    audit.record(
        t.db,
        "rule_set.create",
        actor_user_id=t.user.id,
        target_type="tax_rule_set",
        target_id=row.id,
        metadata={"version": row.version},
        ip=t.ip,
    )
    t.db.refresh(row)
    return _summary(row)


@router.post("/admin/rule-sets/import-seed", response_model=RuleSetSummary, status_code=201)
def import_seed(body: SeedImport, t: TenantDep) -> RuleSetSummary:
    t.require_platform_admin()
    seed = seed_rule_sets().get(body.version)
    if seed is None:
        raise not_found("seed")
    _ensure_new_version(t, seed.version)
    row = store_rule_set(t.db, seed)
    audit.record(
        t.db,
        "rule_set.import_seed",
        actor_user_id=t.user.id,
        target_type="tax_rule_set",
        target_id=row.id,
        metadata={"version": row.version},
        ip=t.ip,
    )
    t.db.refresh(row)
    return _summary(row)


@router.post("/admin/rule-sets/{rule_set_id}/publish", response_model=RuleSetSummary)
def publish(rule_set_id: uuid.UUID, t: TenantDep) -> RuleSetSummary:
    t.require_platform_admin()
    row = t.db.get(TaxRuleSet, rule_set_id)
    if row is None:
        raise not_found("conjunto de regras")
    if row.status != "draft":
        raise AppError(409, "conflict", "só rascunhos podem ser publicados")
    try:
        Engine(rule_set_from_row(row), allow_draft=True)
    except RuleSetError as exc:
        raise AppError(422, "invalid_rule_set", str(exc)[:2000]) from exc
    row.status = "published"
    row.published_at = datetime.now(UTC)
    audit.record(
        t.db,
        "rule_set.publish",
        actor_user_id=t.user.id,
        target_type="tax_rule_set",
        target_id=row.id,
        metadata={"version": row.version},
        ip=t.ip,
    )
    return _summary(row)
