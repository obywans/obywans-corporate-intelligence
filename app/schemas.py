from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["admin", "analyst", "viewer"]
ClaimStatus = Literal["verified", "unverified", "inference", "missing"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=72)
    role: Role


class UserOut(Out):
    id: int
    email: str
    role: str


class EntityIn(BaseModel):
    kind: Literal["company", "person"]
    name: str = Field(min_length=1, max_length=500)
    country: str | None = Field(None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$")
    registration_id: str | None = Field(None, max_length=100)
    lei: str | None = Field(None, pattern="^[A-Z0-9]{20}$")


class EntityOut(Out):
    id: int
    kind: str
    name: str
    lei: str | None
    country: str | None
    jurisdiction: str | None
    status: str | None
    registration_id: str | None
    created_at: datetime


class ResolveIn(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    country: str | None = Field(None, min_length=2, max_length=2)
    kind: Literal["company", "person"] | None = None


class Candidate(BaseModel):
    entity: EntityOut
    score: float
    decision: Literal["match", "candidate"]


class OwnershipIn(BaseModel):
    owner_id: int
    owned_id: int
    percentage: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    as_of: date | None = None
    relation_type: str = Field("OWNERSHIP", min_length=1, max_length=60)
    evidence_id: int | None = None
    investigation_id: int | None = None


class OwnershipOut(Out):
    id: int
    owner_id: int
    owned_id: int
    percentage: Decimal | None
    as_of: date | None
    relation_type: str
    evidence_id: int | None
    investigation_id: int | None


class InvestigationIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    subject_entity_id: int | None = None


class InvestigationOut(Out):
    id: int
    title: str
    description: str
    subject_entity_id: int | None
    status: str
    created_by: int
    created_at: datetime


class AuditOut(Out):
    id: int
    investigation_id: int | None
    user_id: int | None
    action: str
    object_type: str
    object_id: int | None
    detail: dict
    created_at: datetime


class DocumentOut(Out):
    id: int
    investigation_id: int
    filename: str
    content_type: str
    sha256: str
    chars: int = 0
    created_at: datetime


class EvidenceIn(BaseModel):
    source: str = Field(min_length=1, max_length=200)
    reference: str = Field(min_length=1, max_length=2000)
    retrieved_at: datetime | None = None
    data_date: datetime | None = None
    excerpt: str | None = None
    document_id: int | None = None
    entity_id: int | None = None


class EvidenceOut(Out):
    id: int
    investigation_id: int
    source: str
    reference: str
    retrieved_at: datetime
    data_date: datetime | None
    excerpt: str | None
    document_id: int | None
    entity_id: int | None


class ClaimIn(BaseModel):
    text: str = Field(min_length=1)
    status: ClaimStatus = "unverified"
    entity_id: int | None = None
    evidence_ids: list[int] = []


class ClaimPatch(BaseModel):
    status: ClaimStatus
    evidence_ids: list[int] | None = None


class ClaimOut(Out):
    id: int
    investigation_id: int
    entity_id: int | None
    text: str
    status: str
    evidence: list[EvidenceOut]


class RiskIn(BaseModel):
    category: str = Field(min_length=1, max_length=60)
    severity: Literal["low", "medium", "high"]
    description: str = Field(min_length=1)
    entity_id: int | None = None
    evidence_ids: list[int] = Field(min_length=1)  # no risk without evidence


class RiskOut(Out):
    id: int
    investigation_id: int
    entity_id: int | None
    category: str
    severity: str
    description: str
    evidence: list[EvidenceOut]


class GleifIngestIn(BaseModel):
    lei: str | None = Field(None, pattern="^[A-Za-z0-9]{20}$")
    name: str | None = Field(None, min_length=2, max_length=300)


class RegistryIngestIn(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    registration_id: str = Field(min_length=1, max_length=50)


class ReportOut(Out):
    id: int
    investigation_id: int
    version: int
    status: str
    ai_status: str
    created_by: int
    created_at: datetime
    approved_by: int | None
    approved_at: datetime | None
    markdown: str | None = None
