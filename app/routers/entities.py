from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import DB, CurrentUser, Writer, get_or_404
from app.models import Entity, Evidence, Investigation, Ownership
from app.schemas import Candidate, EntityIn, EntityOut, OwnershipIn, OwnershipOut, ResolveIn
from app.services.audit import audit
from app.services.resolution import MATCH, normalize, resolve

router = APIRouter(prefix="/api", tags=["entities"])


def _cands(hits):
    return [Candidate(entity=EntityOut.model_validate(e), score=round(s, 1),
                      decision="match" if s >= MATCH else "candidate") for e, s in hits]


@router.post("/entities", response_model=EntityOut, status_code=201)
def create_entity(body: EntityIn, db: DB, user: Writer, force: bool = False):
    if not force:
        hits = [h for h in resolve(db, body.name, body.country, body.kind) if h[1] >= MATCH]
        if hits:
            raise HTTPException(409, {"message": "Probable duplicate entity; pass force=true to create anyway",
                                      "candidates": [c.model_dump(mode="json") for c in _cands(hits)]})
    e = Entity(kind=body.kind, name=body.name, normalized_name=normalize(body.name), lei=body.lei,
               country=body.country.upper() if body.country else None, registration_id=body.registration_id)
    db.add(e)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An entity with that LEI already exists") from None
    audit(db, user, "create_entity", "entity", e.id, name=e.name)
    db.commit()
    return e


@router.get("/entities", response_model=list[EntityOut])
def list_entities(db: DB, _: CurrentUser, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    return db.scalars(select(Entity).order_by(Entity.id).limit(limit).offset(offset)).all()


@router.get("/entities/search", response_model=list[Candidate])
def search_entities(db: DB, _: CurrentUser, q: str = Query(min_length=1, max_length=300), country: str | None = None):
    return _cands(resolve(db, q, country, limit=10))


@router.post("/entities/resolve", response_model=list[Candidate])
def resolve_entity(body: ResolveIn, db: DB, _: CurrentUser):
    return _cands(resolve(db, body.name, body.country, body.kind))


@router.get("/entities/{entity_id}", response_model=EntityOut)
def get_entity(entity_id: int, db: DB, _: CurrentUser):
    return get_or_404(db, Entity, entity_id)


@router.post("/ownerships", response_model=OwnershipOut, status_code=201)
def create_ownership(body: OwnershipIn, db: DB, user: Writer):
    if body.owner_id == body.owned_id:
        raise HTTPException(422, "owner and owned must differ")
    get_or_404(db, Entity, body.owner_id, "Owner entity")
    get_or_404(db, Entity, body.owned_id, "Owned entity")
    if body.investigation_id:
        get_or_404(db, Investigation, body.investigation_id)
    if body.evidence_id:
        ev = get_or_404(db, Evidence, body.evidence_id)
        if body.investigation_id and ev.investigation_id != body.investigation_id:
            raise HTTPException(422, "Evidence belongs to another investigation")
    o = Ownership(**body.model_dump())
    db.add(o)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Same owner, owned entity and relation type already exists") from None
    audit(db, user, "create_ownership", "ownership", o.id, body.investigation_id, owner=o.owner_id, owned=o.owned_id)
    db.commit()
    return o


@router.get("/entities/{entity_id}/ownerships", response_model=list[OwnershipOut])
def entity_ownerships(entity_id: int, db: DB, _: CurrentUser):
    get_or_404(db, Entity, entity_id)
    return db.scalars(select(Ownership).where((Ownership.owner_id == entity_id) | (Ownership.owned_id == entity_id))
                      .order_by(Ownership.id)).all()
