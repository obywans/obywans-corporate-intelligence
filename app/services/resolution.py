import re
import unicodedata

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entity

LEGAL = {"sa", "sl", "slu", "ltd", "limited", "llc", "inc", "gmbh", "ag", "bv", "nv", "plc", "srl", "spa",
         "sas", "sarl", "co", "corp", "corporation", "company", "ab", "as", "oy", "kft", "sro", "doo",
         "ooo", "pte", "pty", "ug", "kg", "se", "aps", "asa"}
MATCH, CANDIDATE = 95.0, 80.0


def normalize(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().replace(".", "").replace("&", " and ")
    toks = [t for t in re.sub(r"[^a-z0-9]+", " ", s).split() if t not in LEGAL]
    return " ".join(toks) or re.sub(r"\s+", " ", s).strip()


def resolve(db: Session, name: str, country: str | None = None, kind: str | None = None,
            limit: int = 5, min_score: float = CANDIDATE) -> list[tuple[Entity, float]]:
    # shortcut: loads all names of the kind into memory; move to pg_trgm when the table passes ~100k rows
    q = select(Entity)
    if kind:
        q = q.where(Entity.kind == kind)
    ents = list(db.scalars(q))
    if country:
        ents = [e for e in ents if e.country in (None, country.upper())]
    if not ents:
        return []
    names = [e.normalized_name for e in ents]
    hits = process.extract(normalize(name), names, scorer=fuzz.token_sort_ratio, limit=limit, score_cutoff=min_score)
    return [(ents[i], float(score)) for _, score, i in hits]
