"""Auxiliares dos testes da API (no pythonpath do pytest)."""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from synthetic_data.generator import CompanyDataset, YearMonth, generate_company
from synthetic_data.output import render_document

PASSWORD = "senha-forte-123"


@dataclass
class World:
    """Dois escritórios (A e B) e usuários com papéis diferentes."""

    firm_a: uuid.UUID
    firm_b: uuid.UUID
    company_a1: uuid.UUID
    company_a2: uuid.UUID
    company_b1: uuid.UUID
    admin_a: str
    analyst_a: str
    owner_a1: str
    admin_b: str
    platform_admin: str


def login(client: Any, email: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_zip(entries: dict[str, bytes]) -> bytes:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buffer.getvalue()


def upload(client: Any, headers: dict[str, str], company_id: Any, name: str, data: bytes) -> Any:
    return client.post(
        f"/api/v1/companies/{company_id}/documents/upload",
        headers=headers,
        files={"file": (name, data, "application/octet-stream")},
    )


# ----- dados sintéticos -----------------------------------------------------------
# Período no passado: VAL-010 sinaliza datas futuras em relação a hoje.
START = YearMonth(2026, 1)


def dataset(profile: str, seed: int = 3, error_rate: str = "0.30") -> CompanyDataset:
    return generate_company(
        profile, seed=seed, start=START, months=3, error_rate=Decimal(error_rate)
    )


def insert_company(s: Session, firm_id: uuid.UUID, ds: CompanyDataset) -> uuid.UUID:
    c = ds.company.to_dict()
    with s.begin():
        return uuid.UUID(
            str(
                s.execute(
                    text(
                        "INSERT INTO company (firm_id, cnpj, legal_name, trade_name, state, "
                        "city_ibge_code, tax_regime, cbs_ibs_option, sector_profile, "
                        "is_synthetic) VALUES (:f, :cnpj, :ln, :tn, :st, :city, :reg, :opt, "
                        ":sec, true) RETURNING id"
                    ),
                    {
                        "f": firm_id,
                        "cnpj": c["cnpj"],
                        "ln": c["legal_name"],
                        "tn": c["trade_name"],
                        "st": c["state"],
                        "city": c["city_ibge_code"],
                        "reg": c["tax_regime"],
                        "opt": c["cbs_ibs_option"],
                        "sec": c["sector_profile"],
                    },
                ).scalar_one()
            )
        )


def zip_of(ds: CompanyDataset) -> bytes:
    return make_zip({f"{d.access_key}.xml": render_document(d).encode() for d in ds.documents})
