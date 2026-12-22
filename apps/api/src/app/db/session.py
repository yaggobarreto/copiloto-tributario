"""Sessões e contexto de Row-Level Security (SPEC §7.3).

Cada requisição abre UMA transação e define, com `set_config(..., true)` (equivale a SET LOCAL):

    app.user_id      usuário autenticado
    app.firm_ids     escritórios em que o usuário é firm_admin/firm_analyst
    app.company_ids  empresas acessíveis (todas as dos escritórios + vínculos diretos)

As políticas no banco filtram as linhas por essas variáveis. A aplicação conecta com um usuário
de banco sem BYPASSRLS e que não é dono das tabelas.
"""

import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache

from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import Company, Membership

FIRM_ROLES = frozenset({"firm_admin", "firm_analyst"})


@dataclass(frozen=True)
class TenantContext:
    user_id: uuid.UUID
    firm_roles: dict[uuid.UUID, str] = field(default_factory=dict)
    company_roles: dict[uuid.UUID, str] = field(default_factory=dict)
    company_ids: frozenset[uuid.UUID] = frozenset()
    is_platform_admin: bool = False

    @property
    def firm_ids(self) -> frozenset[uuid.UUID]:
        return frozenset(self.firm_roles)

    def can_access_company(self, company_id: uuid.UUID) -> bool:
        return company_id in self.company_ids

    def firm_role(self, firm_id: uuid.UUID) -> str | None:
        return self.firm_roles.get(firm_id)


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, future=True)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def _ids(values: Iterable[uuid.UUID]) -> str:
    return ",".join(sorted(str(v) for v in values))


def set_rls(
    session: Session,
    *,
    user_id: uuid.UUID | None,
    firm_ids: Iterable[uuid.UUID],
    company_ids: Iterable[uuid.UUID],
) -> None:
    session.execute(
        text(
            "SELECT set_config('app.user_id', :u, true), "
            "set_config('app.firm_ids', :f, true), "
            "set_config('app.company_ids', :c, true)"
        ),
        {"u": str(user_id) if user_id else "", "f": _ids(firm_ids), "c": _ids(company_ids)},
    )


def load_tenant_context(
    session: Session, user_id: uuid.UUID, *, is_platform_admin: bool = False
) -> TenantContext:
    """Calcula e aplica o contexto de RLS do usuário dentro da transação atual."""
    set_rls(session, user_id=user_id, firm_ids=(), company_ids=())
    memberships = session.scalars(select(Membership).where(Membership.user_id == user_id)).all()
    firm_roles = {m.firm_id: m.role for m in memberships if m.firm_id and m.role in FIRM_ROLES}
    company_roles = {m.company_id: m.role for m in memberships if m.company_id}
    set_rls(session, user_id=user_id, firm_ids=firm_roles, company_ids=())
    firm_companies = (
        session.scalars(select(Company.id).where(Company.firm_id.in_(firm_roles))).all()
        if firm_roles
        else []
    )
    company_ids = frozenset(firm_companies) | frozenset(company_roles)
    set_rls(session, user_id=user_id, firm_ids=firm_roles, company_ids=company_ids)
    return TenantContext(
        user_id=user_id,
        firm_roles=firm_roles,
        company_roles=company_roles,
        company_ids=company_ids,
        is_platform_admin=is_platform_admin,
    )


@contextmanager
def system_session() -> Iterator[Session]:
    """Transação sem contexto de tenant: só enxerga tabelas sem RLS (usuários, tokens, regras)."""
    with get_session_factory()() as session, session.begin():
        set_rls(session, user_id=None, firm_ids=(), company_ids=())
        yield session


@contextmanager
def scoped_session(
    *, firm_ids: Iterable[uuid.UUID] = (), company_ids: Iterable[uuid.UUID] = ()
) -> Iterator[Session]:
    """Transação com escopo explícito, para workers que recebem o tenant da tarefa."""
    with get_session_factory()() as session, session.begin():
        set_rls(session, user_id=None, firm_ids=firm_ids, company_ids=company_ids)
        yield session
