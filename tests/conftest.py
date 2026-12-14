import json
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5433/oci_test")
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = ""  # never read a developer's .env
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-0123456789abcdef")

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal, engine
from app.main import app
from app.models import Base, User
from app.routers.gleif import get_gleif_client
from app.routers.registry import get_registries
from app.security import create_token, hash_password
from app.services.gleif import GleifClient
from app.services.registry import CzAres, PlKrs

FIXTURES = Path(__file__).parent / "fixtures" / "gleif"
REG_FIXTURES = Path(__file__).parent / "fixtures" / "registry"
ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated():
    """Build the schema through the real Alembic migrations, not create_all."""
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def clean():
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"truncate {names} restart identity cascade"))


def fixture_transport() -> httpx.MockTransport:
    """Serves REAL GLEIF responses recorded in tests/fixtures/gleif; anything not recorded is a 404."""
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path.split("/api/v1/", 1)[1]
        f = FIXTURES / (path.replace("/", "__") + ".json")
        if f.exists():
            return httpx.Response(200, content=f.read_bytes(), headers={"content-type": "application/vnd.api+json"})
        return httpx.Response(404, json={"errors": [{"status": "404", "title": "Resource not found"}]})
    return httpx.MockTransport(handler)


def registry_transport(cz_detail: dict | None = None, pl_record: dict | None = None) -> httpx.MockTransport:
    """Serves REAL ARES and KRS responses recorded in tests/fixtures/registry; any other id is a 404 like the real services.
    cz_detail / pl_record replace the recorded ICO 00177041 / KRS 0000028860 body (used for crafted variants)."""
    def load(name):
        return json.loads((REG_FIXTURES / name).read_text(encoding="utf-8"))

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if req.method == "POST" and p.endswith("/ekonomicke-subjekty/vyhledat"):
            return httpx.Response(200, json=load("cz_search.json"))
        if p.endswith("/ekonomicke-subjekty/00177041"):
            return httpx.Response(200, json=cz_detail or load("cz_00177041.json"))
        if p.endswith("/OdpisAktualny/0000028860") and req.url.params.get("rejestr") == "P":
            return httpx.Response(200, json=pl_record or load("pl_krs_0000028860.json"))
        if "/OdpisAktualny/" in p:
            return httpx.Response(404, json=load("pl_notfound.json"))
        return httpx.Response(404, json=load("cz_notfound.json"))
    return httpx.MockTransport(handler)


def use_registries(transport: httpx.BaseTransport) -> None:
    app.dependency_overrides[get_registries] = lambda: {"CZ": CzAres("https://ares.test/rest", transport), "PL": PlKrs("https://krs.test/api/krs", transport)}


@pytest.fixture
def client():
    app.dependency_overrides[get_gleif_client] = lambda: GleifClient(transport=fixture_transport())
    use_registries(registry_transport())
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _user(role: str) -> dict:
    with SessionLocal() as db:
        u = User(email=f"{role}@example.com", password_hash=hash_password("correct-horse-battery"), role=role)
        db.add(u)
        db.commit()
        return {"Authorization": "Bearer " + create_token(u.id, u.role)}


@pytest.fixture
def admin():
    return _user("admin")


@pytest.fixture
def analyst():
    return _user("analyst")


@pytest.fixture
def viewer():
    return _user("viewer")


@pytest.fixture
def inv(client, analyst):
    r = client.post("/api/investigations", json={"title": "Test case"}, headers=analyst)
    assert r.status_code == 201
    return r.json()["id"]
