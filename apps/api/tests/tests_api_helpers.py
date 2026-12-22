"""Auxiliares dos testes da API (no pythonpath do pytest)."""

import uuid
from dataclasses import dataclass
from typing import Any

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
