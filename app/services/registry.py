"""Official company-registry connectors (CZ ARES, PL KRS). Registry facts keep source URL, retrieval time and the registry's own data date.

Only companies are read. The KRS extract also lists natural persons; the adapter copies a fixed set of company fields and nothing else.
"""
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx
from fastapi import HTTPException
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Entity, Investigation, User
from app.services.audit import audit
from app.services.gleif import _Ctx
from app.services.resolution import normalize

USER_AGENT = "verbatix-corporate-intelligence (open-source due-diligence tool)"
NAME_MIN_SCORE = 90.0


class RegistryError(Exception):
    """Registry unreachable or answered with something unusable (HTTP 502)."""


class SearchNotSupported(Exception):
    pass


@dataclass
class RegistryRecord:
    registry: str
    country: str
    registration_id: str
    name: str
    legal_form: str | None
    status: str  # active | dissolved | unknown
    address: str | None
    registered_on: date | None
    data_date: datetime | None
    source_url: str
    retrieved_at: datetime
    detail: str | None = None  # why status is what it is, when the registry says


@dataclass
class Candidate:
    registration_id: str
    name: str
    address: str | None
    status: str


def _date(s: str | None, fmt: str) -> date | None:
    try:
        return datetime.strptime(s, fmt).date() if s else None
    except ValueError:
        return None


def _dt(d: date | None) -> datetime | None:
    return datetime(d.year, d.month, d.day, tzinfo=UTC) if d else None


class Registry:
    country = ""
    name = ""
    licence_note = "licence not verified"
    supports_search = False

    def __init__(self, base: str, transport: httpx.BaseTransport | None = None):
        self.base = base.rstrip("/")
        self.http = httpx.Client(timeout=25, transport=transport, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})

    def normalize_id(self, raw: str) -> str:
        raise NotImplementedError

    def record_url(self, rid: str) -> str:
        raise NotImplementedError

    def lookup(self, rid: str) -> RegistryRecord | None:
        raise NotImplementedError

    def search(self, name: str, size: int = 10) -> list[Candidate]:
        raise SearchNotSupported(f"{self.name} has no search by name; look up by registration number")

    def _send(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            return self.http.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise RegistryError(f"{self.name} unreachable: {type(e).__name__}") from None

    def _json(self, r: httpx.Response) -> dict:
        try:
            return r.json()
        except ValueError:
            raise RegistryError(f"{self.name} returned invalid JSON") from None


class CzAres(Registry):
    country, name = "CZ", "CZ ARES (Ministerstvo financi)"
    supports_search = True
    # ARES legal-form codes of natural persons (sole traders, farmers, foreign natural persons), read from the ARES code list PravniForma
    NATURAL_PERSON_FORMS = frozenset({"101", "102", "103", "104", "105", "106", "107", "108", "424", "425"})

    def normalize_id(self, raw: str) -> str:
        s = re.sub(r"[\s.\-]", "", raw or "").upper().removeprefix("CZ")
        if not re.fullmatch(r"\d{1,8}", s):
            raise ValueError("Czech ICO must be 1 to 8 digits")
        return s.zfill(8)

    def record_url(self, rid: str) -> str:
        return f"{self.base}/ekonomicke-subjekty/{rid}"

    @staticmethod
    def _status(d: dict) -> str:
        return {"AKTIVNI": "active", "ZANIKLY": "dissolved"}.get((d.get("seznamRegistraci") or {}).get("stavZdrojeRos"), "unknown")

    def lookup(self, rid: str) -> RegistryRecord | None:
        at = datetime.now(UTC)
        r = self._send("GET", self.record_url(rid))
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise RegistryError(f"{self.name} returned HTTP {r.status_code}")
        d = self._json(r)
        if d.get("pravniForma") in self.NATURAL_PERSON_FORMS:
            raise HTTPException(422, f"ARES record {rid} is a natural person (sole trader); this connector ingests companies only and stores nothing")
        return RegistryRecord(
            registry=self.name, country="CZ", registration_id=d.get("ico") or rid, name=d["obchodniJmeno"],
            legal_form=f"ARES legal form code {d['pravniForma']}" if d.get("pravniForma") else None, status=self._status(d),
            address=(d.get("sidlo") or {}).get("textovaAdresa"), registered_on=_date(d.get("datumVzniku"), "%Y-%m-%d"),
            data_date=_dt(_date(d.get("datumAktualizace"), "%Y-%m-%d")), source_url=str(r.url), retrieved_at=at,
            detail="ARES Register of Persons (ROS) source state " + str((d.get("seznamRegistraci") or {}).get("stavZdrojeRos")))

    def search(self, name: str, size: int = 10) -> list[Candidate]:
        r = self._send("POST", f"{self.base}/ekonomicke-subjekty/vyhledat", json={"obchodniJmeno": name, "pocet": size})
        if r.status_code == 404:
            return []
        if r.status_code == 400 and "PRILIS_MNOHO" in r.text:
            raise HTTPException(422, "ARES: too many results for that name; use a longer or more exact name")
        if r.status_code != 200:
            raise RegistryError(f"{self.name} returned HTTP {r.status_code}")
        return [Candidate(d["ico"], d["obchodniJmeno"], (d.get("sidlo") or {}).get("textovaAdresa"), self._status(d))
                for d in self._json(r).get("ekonomickeSubjekty", []) if d.get("pravniForma") not in self.NATURAL_PERSON_FORMS]


class PlKrs(Registry):
    country, name = "PL", "PL KRS Open API (Ministerstwo Sprawiedliwosci)"
    REGISTERS = ("P", "S")  # P: entrepreneurs, S: associations and foundations

    def normalize_id(self, raw: str) -> str:
        s = re.sub(r"[\s.\-]", "", raw or "").upper().removeprefix("KRS")
        if not re.fullmatch(r"\d{1,10}", s):
            raise ValueError("Polish KRS number must be 1 to 10 digits")
        return s.zfill(10)

    def record_url(self, rid: str, register: str = "P") -> str:
        return f"{self.base}/OdpisAktualny/{rid}?rejestr={register}&format=json"

    def lookup(self, rid: str) -> RegistryRecord | None:
        at = datetime.now(UTC)
        for rej in self.REGISTERS:  # a KRS number lives in exactly one register; the other answers 404
            r = self._send("GET", self.record_url(rid, rej))
            if r.status_code == 404:
                continue
            if r.status_code != 200:
                raise RegistryError(f"{self.name} returned HTTP {r.status_code}")
            return self._parse(self._json(r), rid, str(r.url), at)
        return None

    def _parse(self, body: dict, rid: str, url: str, at: datetime) -> RegistryRecord:
        try:
            o = body["odpis"]
            h, d1 = o["naglowekA"], o["dane"]["dzial1"]
            p, s = d1["danePodmiotu"], d1.get("siedzibaIAdres") or {}
            a = s.get("adres") or {}
            nr = "/".join(x for x in (a.get("nrDomu"), a.get("nrLokalu")) if x)
            address = ", ".join(x for x in (" ".join(x for x in (a.get("ulica"), nr) if x),
                                            " ".join(x for x in (a.get("kodPocztowy"), a.get("miejscowosc")) if x), a.get("kraj")) if x) or None
            # shortcut: the key names of the liquidation/bankruptcy section are not verified against a real wound-up entity; 'unknown' is the default
            winding = [k for k, v in (o["dane"].get("dzial6") or {}).items() if v and re.search("likwid|upadl|wykresl", k, re.I)]
            return RegistryRecord(
                registry=self.name, country="PL", registration_id=h.get("numerKRS") or rid, name=p["nazwa"], legal_form=p.get("formaPrawna"),
                status="dissolved" if winding else "unknown", address=address,
                registered_on=_date(h.get("dataRejestracjiWKRS"), "%d.%m.%Y"), data_date=_dt(_date(h.get("stanZDnia"), "%d.%m.%Y")),
                source_url=url, retrieved_at=at, detail=("KRS record has section(s): " + ", ".join(winding)) if winding else None)
        except (KeyError, TypeError, AttributeError):
            raise RegistryError(f"{self.name} returned an unexpected record layout") from None


REGISTRIES: dict[str, type[Registry]] = {"CZ": CzAres, "PL": PlKrs}


def build_registries() -> dict[str, Registry]:
    s = get_settings()
    return {"CZ": CzAres(s.ares_base_url), "PL": PlKrs(s.krs_base_url)}


def registration_key(country: str | None, raw: str | None) -> str | None:
    """'CZ:00177041'. None for countries without an adapter: their ids (for example a register number without its court) are not unique."""
    cls = REGISTRIES.get((country or "").upper())
    if not cls or not raw:
        return None
    try:
        return f"{cls.country}:{cls.normalize_id(cls, raw)}"
    except ValueError:
        return None


def _match(db: Session, key: str, rec: RegistryRecord) -> tuple[Entity | None, str | None]:
    """(entity to reuse, inference text). An id match reuses the entity; a name-only or ambiguous match never merges."""
    ent = db.scalar(select(Entity).where(Entity.registration_key == key))
    if ent:
        return ent, None
    # rows written before registration_key existed carry only the raw id
    legacy = [e for e in db.scalars(select(Entity).where(Entity.country == rec.country, Entity.registration_id.is_not(None),
                                                         Entity.registration_key.is_(None)))
              if registration_key(rec.country, e.registration_id) == key]
    if len(legacy) == 1:
        return legacy[0], None
    if legacy:
        return None, ("Several existing entities carry this registration number (entity ids "
                      + ", ".join(str(e.id) for e in legacy) + "); not merged, review by hand.")
    similar = [e for e in db.scalars(select(Entity).where(Entity.country == rec.country, Entity.kind == "company"))
               if fuzz.token_sort_ratio(normalize(rec.name), e.normalized_name) >= NAME_MIN_SCORE]
    if similar:
        return None, ("An existing entity has a similar name but no matching registration number; not merged: "
                      + "; ".join(f"entity {e.id} {e.name}" + (f" (LEI {e.lei})" if e.lei else "") for e in similar[:5]) + ".")
    return None, None


def ingest(db: Session, user: User, inv: Investigation, reg: Registry, raw_id: str) -> dict:
    try:
        rid = reg.normalize_id(raw_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    key = f"{reg.country}:{rid}"
    try:
        rec = reg.lookup(rid)
    except RegistryError as e:
        db.rollback()
        raise HTTPException(502, str(e)) from None
    cx = _Ctx(db, user, inv)
    at = rec.retrieved_at if rec else datetime.now(UTC)
    if rec is None:
        ent = db.scalar(select(Entity).where(Entity.registration_key == key))
        ev = cx.evidence(reg.name, reg.record_url(rid), at, None, {"registration_id": rid, "result": "404 no record"}, ent)
        n = bool(cx.claim(ent, f"{reg.name} has no record for registration number {rid}.", "missing", ev))
        audit(db, user, "ingest_registry", "entity", ent.id if ent else None, inv.id, country=reg.country, registration_id=rid, found=False)
        db.commit()
        return {"found": False, "country": reg.country, "registration_id": rid, "new_claims": int(n),
                "retrieved_at": at.isoformat(), "source": reg.record_url(rid)}
    ent, doubt = _match(db, key, rec)
    attrs = {"registry": {"name": rec.registry, "legal_form": rec.legal_form, "source_url": rec.source_url}}
    if ent is None:
        ent = Entity(kind="company", name=rec.name, normalized_name=normalize(rec.name), country=rec.country, jurisdiction=rec.country,
                     status=rec.status.upper(), registration_id=rid, registration_key=key, attributes=attrs)
        db.add(ent)
    else:
        ent.registration_key = key
        ent.attributes = {**(ent.attributes or {}), **attrs}
        if ent.lei is None:  # registry-only entity: the registry is the source of its fields; a GLEIF entity keeps GLEIF's
            ent.name, ent.normalized_name, ent.status = rec.name, normalize(rec.name), rec.status.upper()
    db.flush()
    ev = cx.evidence(rec.registry, rec.source_url, rec.retrieved_at, rec.data_date,
                     {"registration_id": rec.registration_id, "name": rec.name, "legal_form": rec.legal_form, "status": rec.status,
                      "registered_on": rec.registered_on.isoformat() if rec.registered_on else None, "detail": rec.detail}, ent)
    texts = [f"Registered name is {rec.name} ({rec.registry}, registration number {rec.registration_id})."]
    if rec.address:
        texts.append(f"Registered address: {rec.address}.")
    if rec.legal_form:
        texts.append(f"Legal form: {rec.legal_form}.")
    if rec.registered_on:
        texts.append(f"Registered on {rec.registered_on.isoformat()}.")
    if rec.status != "unknown":
        texts.append(f"Status in {rec.registry} is {rec.status}.")
    n = sum(bool(cx.claim(ent, t, "verified", ev)) for t in texts)
    if rec.status == "dissolved":
        cx.risk(ent, "registry_status", "high", f"{rec.registry} reports this entity as dissolved or ceased ({rec.detail}).", ev)
    if doubt:
        n += bool(cx.claim(ent, doubt, "inference", ev))
    if raw_id.strip() != rid:  # the user typed something else than the stored form
        n += bool(cx.claim(ent, f"Registration number was supplied as '{raw_id.strip()[:50]}' and read as {rid}.", "unverified", None))
    if inv.subject_entity_id is None:
        inv.subject_entity_id = ent.id
    audit(db, user, "ingest_registry", "entity", ent.id, inv.id, country=reg.country, registration_id=rid, new_claims=n, source_url=rec.source_url)
    db.commit()
    return {"found": True, "entity_id": ent.id, "country": reg.country, "registration_id": rid, "name": ent.name, "status": rec.status,
            "new_claims": n, "merged_with_lei": ent.lei, "retrieved_at": rec.retrieved_at.isoformat(), "source": rec.source_url}
