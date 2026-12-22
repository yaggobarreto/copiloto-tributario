"""Dependências de autenticação e de tenant.

Toda rota com company_id valida o vínculo do usuário (primeira barreira) e roda numa transação
com o contexto de RLS (segunda barreira, no banco). Empresa fora do escopo responde 404, para
não revelar a existência de dados de outros clientes.
"""

import ipaddress
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import forbidden, not_found, unauthorized
from app.core.security import decode_access_token
from app.db.models import AppUser, Company
from app.db.session import TenantContext, get_session_factory, load_tenant_context, set_rls

_bearer = HTTPBearer(auto_error=False)


@dataclass
class Tenant:
    """Sessão do banco + contexto de RLS da requisição."""

    db: Session
    ctx: TenantContext
    user: AppUser
    ip: str | None

    def company(self, company_id: uuid.UUID) -> Company:
        if not self.ctx.can_access_company(company_id):
            raise not_found("empresa")
        company = self.db.get(Company, company_id)
        if company is None:  # RLS também filtra: segunda barreira
            raise not_found("empresa")
        return company

    def require_firm(self, firm_id: uuid.UUID, *, admin: bool = False) -> str:
        role = self.ctx.firm_role(firm_id)
        if role is None:
            raise not_found("escritório")
        if admin and role != "firm_admin":
            raise forbidden("ação restrita ao administrador do escritório")
        return role

    def require_company_staff(self, company: Company) -> None:
        """Ações do escritório (importar, simular, relatórios) exigem papel de escritório."""
        if self.ctx.firm_role(company.firm_id) is None:
            raise forbidden("ação restrita à equipe do escritório")

    def require_platform_admin(self) -> None:
        if not self.ctx.is_platform_admin:
            raise forbidden("ação restrita ao administrador da plataforma")


def client_ip(request: Request) -> str | None:
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def get_tenant(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Iterator[Tenant]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise unauthorized("token inválido ou expirado")
    with get_session_factory()() as session, session.begin():
        set_rls(session, user_id=None, firm_ids=(), company_ids=())
        user = session.get(AppUser, user_id)
        if user is None:
            raise unauthorized("usuário não encontrado")
        ctx = load_tenant_context(session, user.id, is_platform_admin=user.is_platform_admin)
        yield Tenant(db=session, ctx=ctx, user=user, ip=client_ip(request))


TenantDep = Annotated[Tenant, Depends(get_tenant)]
