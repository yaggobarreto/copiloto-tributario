import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.br_ids import is_valid_cnpj, normalize_cnpj
from app.modules.validation.risk import CompanyRisk

TaxRegime = Literal["simples", "presumido", "real"]
CbsIbsOption = Literal["simples_padrao", "simples_hibrido", "regular"]
SectorProfile = Literal["comercio", "servicos", "industria"]
UF = Literal[
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=512)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class DemoInfo(BaseModel):
    enabled: bool
    email: str | None = None
    password: str | None = None


class MembershipOut(BaseModel):
    role: str
    firm_id: uuid.UUID | None
    firm_name: str | None
    company_id: uuid.UUID | None
    company_name: str | None


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_platform_admin: bool
    memberships: list[MembershipOut]


class Branding(BaseModel):
    logo_url: str | None = None
    primary_color: str | None = None
    report_footer: str | None = None


class BrandingUpdate(BaseModel):
    logo_url: str | None = Field(default=None, max_length=200_000)
    primary_color: str | None = None
    report_footer: str | None = Field(default=None, max_length=500)

    @field_validator("logo_url")
    @classmethod
    def _logo(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if v.startswith("https://") or re.match(r"^data:image/(png|jpeg|svg\+xml);base64,", v):
            return v
        raise ValueError("logo_url deve ser https:// ou data:image/(png|jpeg|svg+xml);base64")

    @field_validator("primary_color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError("cor deve estar no formato #RRGGBB")
        return v.upper()


class FirmOut(_Out):
    id: uuid.UUID
    name: str
    cnpj: str | None
    branding: dict[str, Any]
    plan: str


class CompanyCreate(BaseModel):
    cnpj: str
    legal_name: str = Field(min_length=2, max_length=200)
    trade_name: str | None = Field(default=None, max_length=200)
    state: UF
    city_ibge_code: str | None = Field(default=None, pattern=r"^\d{7}$")
    tax_regime: TaxRegime
    cbs_ibs_option: CbsIbsOption | None = None
    main_activity_cnae: str | None = Field(default=None, pattern=r"^\d{7}$")
    sector_profile: SectorProfile | None = None

    @field_validator("cnpj")
    @classmethod
    def _cnpj(cls, v: str) -> str:
        cnpj = normalize_cnpj(v)
        if not is_valid_cnpj(cnpj):
            raise ValueError("CNPJ inválido")
        return cnpj


class CompanyUpdate(BaseModel):
    trade_name: str | None = Field(default=None, max_length=200)
    tax_regime: TaxRegime | None = None
    cbs_ibs_option: CbsIbsOption | None = None
    sector_profile: SectorProfile | None = None


class CompanyOut(_Out):
    id: uuid.UUID
    firm_id: uuid.UUID
    cnpj: str
    legal_name: str
    trade_name: str | None
    state: str
    city_ibge_code: str | None
    tax_regime: str
    cbs_ibs_option: str | None
    main_activity_cnae: str | None
    sector_profile: str | None
    is_synthetic: bool
    created_at: datetime


class CompanyListItem(CompanyOut):
    risk: CompanyRisk
