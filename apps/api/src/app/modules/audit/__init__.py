"""Trilha de auditoria (SPEC §17).

Usa INSERT sem RETURNING: com RLS, linhas devolvidas por RETURNING também precisam passar pela
política de leitura, e eventos como login não têm escritório nem empresa.
"""

import uuid
from typing import Any

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.db.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    actor_user_id: uuid.UUID | None = None,
    firm_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object = None,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    db.execute(
        insert(AuditLog).values(
            actor_user_id=actor_user_id,
            firm_id=firm_id,
            company_id=company_id,
            action=action,
            target_type=target_type,
            target_id=None if target_id is None else str(target_id),
            metadata_=metadata or {},
            ip_address=ip,
        )
    )
