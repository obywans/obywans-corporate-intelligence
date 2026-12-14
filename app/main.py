import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from app.config import get_settings
from app.db import SessionLocal
from app.logging_conf import setup_logging
from app.models import User
from app.routers import auth, entities, gleif, investigations, registry
from app.security import hash_password

log = logging.getLogger("app")


def bootstrap_admin() -> None:
    s = get_settings()
    if not (s.bootstrap_admin_email and s.bootstrap_admin_password):
        return
    if len(s.bootstrap_admin_password) < 12:
        raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters")
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is None:
            db.add(User(email=s.bootstrap_admin_email.lower(), password_hash=hash_password(s.bootstrap_admin_password), role="admin"))
            db.commit()
            log.info("bootstrap admin created", extra={"email": s.bootstrap_admin_email})


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(get_settings().log_level)
    bootstrap_admin()
    yield


DESCRIPTION = (
    "Corporate due-diligence API: entities, ownership links, evidence-backed claims, risk signals, GLEIF ingestion and reviewed reports. "
    "Sign in with POST /api/auth/login, then send the returned token as 'Authorization: Bearer <token>'. "
    "Writes need the analyst or admin role. Report approval is a human step."
)
app = FastAPI(title="Verbatix Corporate Intelligence", version="0.3.0", description=DESCRIPTION, lifespan=lifespan)


@app.middleware("http")
async def access_log(request: Request, call_next):
    rid, t0 = uuid.uuid4().hex[:12], time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid, "path": request.url.path})
        return JSONResponse({"detail": "Internal server error"}, status_code=500)
    resp.headers["X-Request-ID"] = rid
    log.info("request", extra={"request_id": rid, "method": request.method, "path": request.url.path,
                               "status": resp.status_code, "ms": round((time.perf_counter() - t0) * 1000, 1)})
    return resp


@app.get("/health", tags=["ops"])
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("select 1"))
    except Exception:
        return JSONResponse({"status": "unhealthy"}, status_code=503)
    return {"status": "ok"}


for r in (auth.router, entities.router, gleif.router, registry.router, investigations.router):
    app.include_router(r)
app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
