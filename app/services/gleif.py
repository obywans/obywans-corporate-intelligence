"""GLEIF ingestion. Every stored fact keeps its source URL, retrieval time and the data's own date."""
import json
import re
from datetime import UTC, datetime

import httpx
from fastapi import HTTPException
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Claim, Entity, Evidence, Investigation, Ownership, RiskSignal, User
from app.services.audit import audit
from app.services.resolution import normalize

LEI_RE = re.compile("^[A-Z0-9]{20}$")
NAME_MIN_SCORE = 90.0


class GleifError(Exception):
    pass


class GleifClient:
    def __init__(self, base: str | None = None, transport: httpx.BaseTransport | None = None):
        self.base = (base or get_settings().gleif_base_url).rstrip("/")
        self.http = httpx.Client(timeout=25, transport=transport, headers={"Accept": "application/vnd.api+json"})

    def get(self, path: str, params: dict | None = None) -> tuple[dict | None, str, datetime]:
        """Returns (json or None on 404, url, retrieved_at)."""
        url = f"{self.base}/{path}"
        at = datetime.now(UTC)
        try:
            r = self.http.get(url, params=params)
        except httpx.HTTPError as e:
            raise GleifError(f"GLEIF unreachable: {type(e).__name__}") from None
        if r.status_code == 404:
            return None, str(r.url), at
        if r.status_code != 200:
            raise GleifError(f"GLEIF returned HTTP {r.status_code}")
        try:
            return r.json(), str(r.url), at
        except ValueError:
            raise GleifError("GLEIF returned invalid JSON") from None

    def search(self, name: str, size: int = 10) -> list[dict]:
        # fulltext ranks poorly for exact names, so exact legal-name hits go first
        out: dict[str, dict] = {}
        for flt in ("filter[entity.legalName]", "filter[fulltext]"):
            body, _, _ = self.get("lei-records", {flt: name, "page[size]": size})
            for d in (body or {}).get("data", []):
                out.setdefault(d["id"], d)
        return list(out.values())[:size]


def _dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None
    except ValueError:
        return None


def _addr(a: dict) -> str:
    parts = [*(a.get("addressLines") or []), a.get("postalCode"), a.get("city"), a.get("country")]
    return ", ".join(p for p in parts if p)


def upsert_entity(db: Session, rec: dict) -> Entity:
    a = rec["attributes"]
    e = a["entity"]
    ent = db.scalar(select(Entity).where(Entity.lei == rec["id"]))
    from app.services.registry import registration_key  # local: registry imports this module
    key = registration_key((e.get("jurisdiction") or "")[:2] or (e.get("legalAddress") or {}).get("country"), e.get("registeredAs"))
    if ent is None and key:  # an entity first ingested from a registry gets its LEI here instead of a duplicate
        ent = db.scalar(select(Entity).where(Entity.registration_key == key, Entity.lei.is_(None)))
    name = e["legalName"]["name"]
    vals = dict(kind="company", name=name, normalized_name=normalize(name), lei=rec["id"],
                country=(e.get("legalAddress") or {}).get("country"), jurisdiction=e.get("jurisdiction"),
                status=e.get("status"), registration_id=e.get("registeredAs"),
                attributes={**(ent.attributes if ent else {}), "gleif": {"legalForm": e.get("legalForm"), "category": e.get("category"),
                                                                        "registration": a.get("registration")}})
    if key and not db.scalar(select(Entity.id).where(Entity.registration_key == key, Entity.id != (ent.id if ent else -1))):
        vals["registration_key"] = key
    if ent is None:
        ent = Entity(**vals)
        db.add(ent)
    else:
        for k, v in vals.items():
            setattr(ent, k, v)
    db.flush()
    return ent


class _Ctx:
    def __init__(self, db: Session, user: User, inv: Investigation):
        self.db, self.user, self.inv = db, user, inv

    def evidence(self, source: str, url: str, at: datetime, data_date: datetime | None, excerpt: dict,
                 entity: Entity | None) -> Evidence:
        ev = Evidence(investigation_id=self.inv.id, source=source, reference=url, retrieved_at=at,
                      data_date=data_date, excerpt=json.dumps(excerpt, ensure_ascii=False)[:4000],
                      entity_id=entity.id if entity else None, created_by=self.user.id)
        self.db.add(ev)
        self.db.flush()
        return ev

    def claim(self, entity: Entity | None, text: str, status: str, ev: Evidence | None) -> Claim | None:
        eid = entity.id if entity else None
        old = self.db.scalar(select(Claim).where(Claim.investigation_id == self.inv.id,
                                                 Claim.entity_id.is_(eid) if eid is None else Claim.entity_id == eid, Claim.text == text))
        if old:  # re-ingest: keep the claim, attach the fresh retrieval as extra evidence
            if ev:
                old.evidence.append(ev)
            return None
        c = Claim(investigation_id=self.inv.id, entity_id=eid, text=text, status=status,
                  created_by=self.user.id, evidence=[ev] if ev else [])
        self.db.add(c)
        self.db.flush()
        return c

    def risk(self, entity: Entity, category: str, severity: str, desc: str, ev: Evidence) -> None:
        if self.db.scalar(select(RiskSignal.id).where(RiskSignal.investigation_id == self.inv.id,
                                                      RiskSignal.entity_id == entity.id,
                                                      RiskSignal.category == category)):
            return
        self.db.add(RiskSignal(investigation_id=self.inv.id, entity_id=entity.id, category=category,
                               severity=severity, description=desc, created_by=self.user.id, evidence=[ev]))


REL_LABEL = {"direct": ("IS_DIRECTLY_CONSOLIDATED_BY", "directly"),
             "ultimate": ("IS_ULTIMATELY_CONSOLIDATED_BY", "ultimately")}


def resolve_lei(client: GleifClient, lei: str | None, name: str | None) -> str:
    if lei:
        lei = lei.upper()
        if not LEI_RE.match(lei):
            raise HTTPException(422, "LEI must be 20 alphanumeric characters")
        return lei
    if not name:
        raise HTTPException(422, "Provide lei or name")
    cands = client.search(name)
    scored = sorted(((fuzz.token_sort_ratio(normalize(name), normalize(c["attributes"]["entity"]["legalName"]["name"])), c)
                     for c in cands), key=lambda x: -x[0])
    if not scored or scored[0][0] < NAME_MIN_SCORE:
        raise HTTPException(404, {"message": "No GLEIF record matches that name closely enough; ingest by LEI",
                                  "candidates": [{"lei": c["id"], "name": c["attributes"]["entity"]["legalName"]["name"],
                                                  "country": c["attributes"]["entity"]["legalAddress"]["country"]}
                                                 for _, c in scored[:5]]})
    return scored[0][1]["id"]


def ingest(db: Session, user: User, inv: Investigation, client: GleifClient, lei: str | None, name: str | None) -> dict:
    try:
        lei = resolve_lei(client, lei, name)
        body, url, at = client.get(f"lei-records/{lei}")
        if body is None:
            raise HTTPException(404, f"LEI {lei} not found in GLEIF")
        rec = body["data"]
        ent = upsert_entity(db, rec)
        e, reg = rec["attributes"]["entity"], rec["attributes"]["registration"]
        cx = _Ctx(db, user, inv)
        ev = cx.evidence("GLEIF lei-records", url, at, _dt(reg.get("lastUpdateDate")),
                         {"lei": lei, "legalName": e["legalName"]["name"], "status": e.get("status"),
                          "registrationStatus": reg.get("status"), "corroborationLevel": reg.get("corroborationLevel"),
                          "registeredAs": e.get("registeredAs"), "jurisdiction": e.get("jurisdiction")}, ent)
        n_claims = 0
        texts = [f"Legal name is {e['legalName']['name']} (LEI {lei}).",
                 f"Legal address: {_addr(e['legalAddress'])}.",
                 f"Entity status in GLEIF is {e.get('status')}; LEI registration status is {reg.get('status')} "
                 f"(corroboration: {reg.get('corroborationLevel')})."]
        if e.get("registeredAs"):
            texts.append(f"Business register number {e['registeredAs']} (registration authority {(e.get('registeredAt') or {}).get('id')}).")
        for t in texts:
            n_claims += bool(cx.claim(ent, t, "verified", ev))
        if e.get("status") != "ACTIVE":
            cx.risk(ent, "entity_status", "high", f"GLEIF entity status is {e.get('status')}, not ACTIVE.", ev)
        if reg.get("status") != "ISSUED":
            cx.risk(ent, "lei_registration", "medium", f"LEI registration status is {reg.get('status')}, not ISSUED.", ev)
        if reg.get("corroborationLevel") != "FULLY_CORROBORATED":
            cx.risk(ent, "weak_corroboration", "low", f"Corroboration level is {reg.get('corroborationLevel')}.", ev)
        if inv.subject_entity_id is None:
            inv.subject_entity_id = ent.id
        parents = {}
        for kind, (rtype, adverb) in REL_LABEL.items():
            rel, rurl, rat = client.get(f"lei-records/{lei}/{kind}-parent-relationship")
            if rel is not None:
                ra = rel["data"]["attributes"]
                end = ra["relationship"]["endNode"]["id"]
                pbody, purl, pat = client.get(f"lei-records/{end}")
                if pbody is None:
                    raise GleifError(f"Parent LEI {end} listed in relationship but its record was not found")
                parent = upsert_entity(db, pbody["data"])
                rev = cx.evidence("GLEIF relationship-records", rurl, rat, _dt(ra["registration"].get("lastUpdateDate")),
                                  {"type": ra["relationship"]["type"], "status": ra["relationship"]["status"],
                                   "child": lei, "parent": end, "periods": ra["relationship"].get("periods"),
                                   "corroborationReference": ra["registration"].get("corroborationReference")}, parent)
                start = next((p.get("startDate") for p in ra["relationship"].get("periods", [])
                              if p.get("type") == "RELATIONSHIP_PERIOD"), None)
                if db.scalar(select(Ownership.id).where(Ownership.owner_id == parent.id, Ownership.owned_id == ent.id,
                                                        Ownership.relation_type == rtype)) is None:
                    db.add(Ownership(owner_id=parent.id, owned_id=ent.id, percentage=None,
                                     as_of=_dt(start).date() if start else None, relation_type=rtype,
                                     evidence_id=rev.id, investigation_id=inv.id))
                n_claims += bool(cx.claim(ent, f"{ent.name} is {adverb} consolidated by {parent.name} (LEI {end}); "
                                          "GLEIF reports accounting consolidation and gives no ownership percentage.",
                                          "verified", rev))
                parents[kind] = end
            else:
                exc, eurl, eat = client.get(f"lei-records/{lei}/{kind}-parent-reporting-exception")
                if exc is not None:
                    xa = exc["data"]["attributes"]
                    xev = cx.evidence("GLEIF reporting-exceptions", eurl, eat, None,
                                      {"category": xa.get("category"), "reason": xa.get("reason")}, ent)
                    txt = f"No {kind} parent is published; GLEIF reporting exception reason: {xa.get('reason')}."
                else:
                    xev = cx.evidence("GLEIF relationship-records", rurl, rat, None,
                                      {"result": "404 no relationship record and no reporting exception"}, ent)
                    txt = f"GLEIF has neither a {kind} parent relationship nor a reporting exception for this entity."
                n_claims += bool(cx.claim(ent, txt, "missing", xev))
        audit(db, user, "ingest_gleif", "entity", ent.id, inv.id, lei=lei, new_claims=n_claims, source_url=url)
        db.commit()
        return {"entity_id": ent.id, "lei": lei, "name": ent.name, "new_claims": n_claims, "parents": parents,
                "retrieved_at": at.isoformat(), "source": url}
    except GleifError as e:
        db.rollback()
        raise HTTPException(502, str(e)) from None
