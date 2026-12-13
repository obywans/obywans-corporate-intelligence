from datetime import UTC, datetime

from markdown_it import MarkdownIt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Claim, Document, Entity, Evidence, Investigation, Ownership, Report, RiskSignal
from app.services import ai

_md = MarkdownIt("commonmark", {"html": False}).enable("table")
SECTIONS = [("verified", "1. Verified facts"), ("unverified", "2. Unverified claims"),
            ("inference", "3. Inferences"), ("missing", "4. Missing information")]


def _esc(s: str | None) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def _refs(evs) -> str:
    return " ".join(f"[E{e.id}]" for e in evs) or "(no evidence)"


def build_markdown(db: Session, inv: Investigation, ai_text: str | None, ai_note: str) -> str:
    claims = db.scalars(select(Claim).where(Claim.investigation_id == inv.id).order_by(Claim.id)).all()
    risks = db.scalars(select(RiskSignal).where(RiskSignal.investigation_id == inv.id).order_by(RiskSignal.id)).all()
    evs = db.scalars(select(Evidence).where(Evidence.investigation_id == inv.id).order_by(Evidence.id)).all()
    docs = db.scalars(select(Document).where(Document.investigation_id == inv.id).order_by(Document.id)).all()
    owns = db.scalars(select(Ownership).where(Ownership.investigation_id == inv.id).order_by(Ownership.id)).all()
    names = {e.id: e.name for e in db.scalars(select(Entity))}
    subj = names.get(inv.subject_entity_id, "not set")
    L = [f"# Executive report: {_esc(inv.title)}", "",
         f"- Investigation: #{inv.id}", f"- Subject: {_esc(subj)}",
         f"- Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
         "- Status: DRAFT until approved by a human reviewer", ""]
    for status, title in SECTIONS:
        items = [c for c in claims if c.status == status]
        L += [f"## {title} ({len(items)})", ""]
        L += [f"- {_esc(c.text)} {_refs(c.evidence)}" for c in items] or ["- None."]
        L.append("")
    L += [f"## 5. Ownership and control ({len(owns)})", ""]
    if owns:
        L += ["| Owner | Owned | % | As of | Type | Evidence |", "|---|---|---|---|---|---|"]
        L += [f"| {_esc(names.get(o.owner_id))} | {_esc(names.get(o.owned_id))} | "
              f"{o.percentage if o.percentage is not None else 'not reported'} | {o.as_of or 'unknown'} | "
              f"{_esc(o.relation_type)} | {f'[E{o.evidence_id}]' if o.evidence_id else '(no evidence)'} |" for o in owns]
    else:
        L.append("- None recorded.")
    L += ["", f"## 6. Risk signals ({len(risks)})", ""]
    L += [f"- **{r.severity.upper()}** {_esc(r.category)}: {_esc(r.description)} {_refs(r.evidence)}" for r in risks] or ["- None."]
    L += ["", "## 7. AI summary (INFERENCE, not verified fact)", ""]
    L.append(ai_text if ai_text else ai_note)
    L += ["", f"## 8. Evidence index ({len(evs)})", ""]
    L += [f"- [E{e.id}] {_esc(e.source)} | {_esc(e.reference)} | retrieved {e.retrieved_at:%Y-%m-%d %H:%M UTC} | "
          f"data date {e.data_date:%Y-%m-%d}" if e.data_date else
          f"- [E{e.id}] {_esc(e.source)} | {_esc(e.reference)} | retrieved {e.retrieved_at:%Y-%m-%d %H:%M UTC} | data date unknown"
          for e in evs] or ["- None."]
    L += ["", f"## 9. Documents ({len(docs)})", ""]
    L += [f"- {_esc(d.filename)} (sha256 {d.sha256[:16]}...)" for d in docs] or ["- None."]
    return "\n".join(L) + "\n"


def generate(db: Session, inv: Investigation, user) -> Report:
    ai_text, ai_status = None, "unavailable"
    note = "AI summary not available (no AI provider configured)."
    if get_settings().ai_enabled:
        try:
            ai_text = ai.summarize(build_markdown(db, inv, None, ""))
            ai_status = "generated"
            ai_text = "> AI-generated. Treat as inference; it was not verified against evidence.\n\n" + ai_text
        except ai.AiError as e:
            ai_status, note = "failed", f"AI summary not available (provider error: {e})."
    md = build_markdown(db, inv, ai_text, note)
    version = (db.scalar(select(Report.version).where(Report.investigation_id == inv.id).order_by(Report.version.desc())) or 0) + 1
    body = _md.render(md)
    html = ("<!doctype html><html><head><meta charset='utf-8'><title>Report</title><style>body{font-family:system-ui;"
            "max-width:900px;margin:2rem auto;line-height:1.5}table{border-collapse:collapse}td,th{border:1px solid #ccc;"
            "padding:4px 8px}</style></head><body>" + body + "</body></html>")
    r = Report(investigation_id=inv.id, version=version, markdown=md, html=html, ai_status=ai_status, created_by=user.id)
    db.add(r)
    db.flush()
    return r
