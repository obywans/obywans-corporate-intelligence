import hashlib
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.deps import DB, CurrentUser, Writer, get_or_404
from app.models import AuditLog, Claim, Document, Entity, Evidence, Investigation, Report, RiskSignal
from app.routers.gleif import get_gleif_client
from app.routers.registry import get_registries, pick
from app.schemas import (
    AuditOut,
    ClaimIn,
    ClaimOut,
    ClaimPatch,
    DocumentOut,
    EvidenceIn,
    EvidenceOut,
    GleifIngestIn,
    InvestigationIn,
    InvestigationOut,
    RegistryIngestIn,
    ReportOut,
    RiskIn,
    RiskOut,
)
from app.services import gleif as gl
from app.services import registry as rg
from app.services.audit import audit
from app.services.documents import extract_text
from app.services.report import generate

router = APIRouter(prefix="/api", tags=["investigations"])


def _inv(db, inv_id: int) -> Investigation:
    return get_or_404(db, Investigation, inv_id, "Investigation")


def _evidence(db, inv_id: int, ids: list[int]) -> list[Evidence]:
    found = {e.id: e for e in db.scalars(select(Evidence).where(Evidence.id.in_(ids), Evidence.investigation_id == inv_id))}
    missing = sorted(set(ids) - set(found))
    if missing:
        raise HTTPException(422, f"Evidence not found in this investigation: {missing}")
    return [found[i] for i in dict.fromkeys(ids)]


def _check_entity(db, entity_id: int | None):
    if entity_id is not None:
        get_or_404(db, Entity, entity_id)


@router.post("/investigations", response_model=InvestigationOut, status_code=201)
def create_investigation(body: InvestigationIn, db: DB, user: Writer):
    _check_entity(db, body.subject_entity_id)
    inv = Investigation(**body.model_dump(), created_by=user.id)
    db.add(inv)
    db.flush()
    audit(db, user, "create_investigation", "investigation", inv.id, inv.id, title=inv.title)
    db.commit()
    return inv


@router.get("/investigations", response_model=list[InvestigationOut])
def list_investigations(db: DB, _: CurrentUser):
    return db.scalars(select(Investigation).order_by(Investigation.id.desc())).all()


@router.get("/investigations/{inv_id}", response_model=InvestigationOut)
def get_investigation(inv_id: int, db: DB, _: CurrentUser):
    return _inv(db, inv_id)


@router.get("/investigations/{inv_id}/audit", response_model=list[AuditOut])
def investigation_audit(inv_id: int, db: DB, _: CurrentUser):
    _inv(db, inv_id)
    return db.scalars(select(AuditLog).where(AuditLog.investigation_id == inv_id).order_by(AuditLog.id)).all()


# documents
@router.post("/investigations/{inv_id}/documents", response_model=DocumentOut, status_code=201)
def upload_document(inv_id: int, db: DB, user: Writer, file: Annotated[UploadFile, File()]):
    _inv(db, inv_id)
    data = file.file.read(10 * 1024 * 1024 + 1)
    text = extract_text(file.filename or "upload", file.content_type or "", data)
    d = Document(investigation_id=inv_id, filename=(file.filename or "upload")[:300],
                 content_type=file.content_type or "application/octet-stream",
                 sha256=hashlib.sha256(data).hexdigest(), text=text, created_by=user.id)
    db.add(d)
    db.flush()
    audit(db, user, "upload_document", "document", d.id, inv_id, filename=d.filename, chars=len(text))
    db.commit()
    return DocumentOut(id=d.id, investigation_id=inv_id, filename=d.filename, content_type=d.content_type,
                       sha256=d.sha256, chars=len(text), created_at=d.created_at)


@router.get("/investigations/{inv_id}/documents", response_model=list[DocumentOut])
def list_documents(inv_id: int, db: DB, _: CurrentUser):
    _inv(db, inv_id)
    return [DocumentOut(id=d.id, investigation_id=inv_id, filename=d.filename, content_type=d.content_type,
                        sha256=d.sha256, chars=len(d.text), created_at=d.created_at)
            for d in db.scalars(select(Document).where(Document.investigation_id == inv_id).order_by(Document.id))]


@router.get("/documents/{doc_id}/text")
def document_text(doc_id: int, db: DB, _: CurrentUser):
    return {"id": doc_id, "text": get_or_404(db, Document, doc_id).text}


# evidence
@router.post("/investigations/{inv_id}/evidence", response_model=EvidenceOut, status_code=201)
def add_evidence(inv_id: int, body: EvidenceIn, db: DB, user: Writer):
    _inv(db, inv_id)
    _check_entity(db, body.entity_id)
    if body.document_id and get_or_404(db, Document, body.document_id).investigation_id != inv_id:
        raise HTTPException(422, "Document belongs to another investigation")
    data = body.model_dump()
    data["retrieved_at"] = data["retrieved_at"] or datetime.now(UTC)
    ev = Evidence(**data, investigation_id=inv_id, created_by=user.id)
    db.add(ev)
    db.flush()
    audit(db, user, "add_evidence", "evidence", ev.id, inv_id, source=ev.source)
    db.commit()
    return ev


@router.get("/investigations/{inv_id}/evidence", response_model=list[EvidenceOut])
def list_evidence(inv_id: int, db: DB, _: CurrentUser):
    _inv(db, inv_id)
    return db.scalars(select(Evidence).where(Evidence.investigation_id == inv_id).order_by(Evidence.id)).all()


# claims
def _need_evidence(status: str, evs: list):
    if status == "verified" and not evs:
        raise HTTPException(422, "A verified claim needs at least one evidence item")


@router.post("/investigations/{inv_id}/claims", response_model=ClaimOut, status_code=201)
def add_claim(inv_id: int, body: ClaimIn, db: DB, user: Writer):
    _inv(db, inv_id)
    _check_entity(db, body.entity_id)
    evs = _evidence(db, inv_id, body.evidence_ids)
    _need_evidence(body.status, evs)
    c = Claim(investigation_id=inv_id, entity_id=body.entity_id, text=body.text, status=body.status,
              created_by=user.id, evidence=evs)
    db.add(c)
    db.flush()
    audit(db, user, "add_claim", "claim", c.id, inv_id, status=c.status)
    db.commit()
    return c


@router.get("/investigations/{inv_id}/claims", response_model=list[ClaimOut])
def list_claims(inv_id: int, db: DB, _: CurrentUser, status: str | None = None):
    _inv(db, inv_id)
    q = select(Claim).where(Claim.investigation_id == inv_id).order_by(Claim.id)
    if status:
        q = q.where(Claim.status == status)
    return db.scalars(q).all()


@router.patch("/claims/{claim_id}", response_model=ClaimOut)
def patch_claim(claim_id: int, body: ClaimPatch, db: DB, user: Writer):
    c = get_or_404(db, Claim, claim_id)
    if body.evidence_ids is not None:
        c.evidence = _evidence(db, c.investigation_id, body.evidence_ids)
    _need_evidence(body.status, c.evidence)
    old, c.status = c.status, body.status
    audit(db, user, "change_claim_status", "claim", c.id, c.investigation_id, old=old, new=c.status)
    db.commit()
    return c


# risks
@router.post("/investigations/{inv_id}/risks", response_model=RiskOut, status_code=201)
def add_risk(inv_id: int, body: RiskIn, db: DB, user: Writer):
    _inv(db, inv_id)
    _check_entity(db, body.entity_id)
    r = RiskSignal(investigation_id=inv_id, entity_id=body.entity_id, category=body.category, severity=body.severity,
                   description=body.description, created_by=user.id, evidence=_evidence(db, inv_id, body.evidence_ids))
    db.add(r)
    db.flush()
    audit(db, user, "add_risk", "risk_signal", r.id, inv_id, severity=r.severity)
    db.commit()
    return r


@router.get("/investigations/{inv_id}/risks", response_model=list[RiskOut])
def list_risks(inv_id: int, db: DB, _: CurrentUser):
    _inv(db, inv_id)
    return db.scalars(select(RiskSignal).where(RiskSignal.investigation_id == inv_id).order_by(RiskSignal.id)).all()


# GLEIF
@router.post("/investigations/{inv_id}/ingest/gleif")
def ingest_gleif(inv_id: int, body: GleifIngestIn, db: DB, user: Writer, client: Annotated[gl.GleifClient, Depends(get_gleif_client)]):
    inv = _inv(db, inv_id)
    return gl.ingest(db, user, inv, client, body.lei, body.name)


@router.post("/investigations/{inv_id}/ingest/registry")
def ingest_registry(inv_id: int, body: RegistryIngestIn, db: DB, user: Writer, registries: Annotated[dict, Depends(get_registries)]):
    inv = _inv(db, inv_id)
    return rg.ingest(db, user, inv, pick(registries, body.country), body.registration_id)


# reports
@router.post("/investigations/{inv_id}/reports", response_model=ReportOut, status_code=201)
def create_report(inv_id: int, db: DB, user: Writer):
    inv = _inv(db, inv_id)
    r = generate(db, inv, user)
    audit(db, user, "generate_report", "report", r.id, inv_id, version=r.version, ai_status=r.ai_status)
    db.commit()
    return r


@router.get("/investigations/{inv_id}/reports", response_model=list[ReportOut])
def list_reports(inv_id: int, db: DB, _: CurrentUser):
    _inv(db, inv_id)
    return db.scalars(select(Report).where(Report.investigation_id == inv_id).order_by(Report.version.desc())).all()


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: int, db: DB, _: CurrentUser):
    return get_or_404(db, Report, report_id)


@router.get("/reports/{report_id}/html", response_class=HTMLResponse)
def report_html(report_id: int, db: DB, _: CurrentUser):
    return get_or_404(db, Report, report_id).html


@router.post("/reports/{report_id}/approve", response_model=ReportOut)
def approve_report(report_id: int, db: DB, user: Writer):
    r = get_or_404(db, Report, report_id)
    if r.status == "approved":
        raise HTTPException(409, "Report already approved")
    r.status, r.approved_by, r.approved_at = "approved", user.id, datetime.now(UTC)
    audit(db, user, "approve_report", "report", r.id, r.investigation_id, version=r.version)
    db.commit()
    return r
