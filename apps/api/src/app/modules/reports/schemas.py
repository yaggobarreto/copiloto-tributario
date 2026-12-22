import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ReportCreate(BaseModel):
    simulation_id: uuid.UUID | None = None
    """Simulação de regime base do relatório. Sem valor, usa a mais recente da empresa."""


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    simulation_ids: list[uuid.UUID]
    status: str
    """pending, ready ou failed."""
    error: str | None
    created_at: datetime
    download_url: str | None = None
    """URL assinada de curta duração, presente quando `status` é ready."""
    filename: str | None = None
