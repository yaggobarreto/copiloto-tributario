import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BatchOut(_ORM):
    id: uuid.UUID
    company_id: uuid.UUID
    status: str
    original_filename: str
    total_files: int
    processed: int
    succeeded: int
    duplicates: int
    failed: int
    errors: list[dict[str, Any]]
    created_at: datetime
    finished_at: datetime | None


class DocumentListItem(_ORM):
    id: uuid.UUID
    access_key: str
    doc_type: str
    direction: str
    issue_date: date
    issuer_cnpj: str
    issuer_name: str | None
    recipient_cnpj: str | None
    recipient_name: str | None
    total_amount: Decimal
    cbs_amount: Decimal | None
    ibs_state_amount: Decimal | None
    ibs_city_amount: Decimal | None
    has_tax_group: bool
    open_issues: int = 0


class DocumentItemOut(_ORM):
    id: uuid.UUID
    item_number: int
    description: str
    ncm: str | None
    nbs: str | None
    cfop: str | None
    c_class_trib: str | None
    cst_ibs_cbs: str | None
    quantity: Decimal
    unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal
    cbs_base: Decimal | None
    cbs_rate: Decimal | None
    """Percentual, como no XML (8.8000 = 8,8%)."""
    cbs_amount: Decimal | None
    ibs_base: Decimal | None
    ibs_state_rate: Decimal | None
    ibs_city_rate: Decimal | None
    ibs_amount: Decimal | None


class IssueOut(_ORM):
    id: uuid.UUID
    company_id: uuid.UUID
    document_id: uuid.UUID | None
    item_id: uuid.UUID | None
    code: str
    severity: str
    message: str
    details: dict[str, Any]
    status: str
    created_at: datetime


class DocumentOut(DocumentListItem):
    company_id: uuid.UUID
    batch_id: uuid.UUID | None
    issuer_regime: str | None
    parse_version: str
    created_at: datetime
    items: list[DocumentItemOut]
    issues: list[IssueOut] = []
