"""Hits the REAL GLEIF API. Run with: pytest -m live"""
import pytest

from app.services.gleif import GleifClient

pytestmark = pytest.mark.live


def test_live_ingest_end_to_end(analyst):
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        inv = c.post("/api/investigations", json={"title": "live"}, headers=analyst).json()["id"]
        r = c.post(f"/api/investigations/{inv}/ingest/gleif", json={"lei": "5067006V17V2546PTO87"}, headers=analyst)
        assert r.status_code == 200, r.text
        assert r.json()["parents"]["ultimate"] == "549300EEJH4FEPDBBR25"
        ev = c.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()
        assert all(e["reference"].startswith("https://api.gleif.org/") for e in ev)


def test_live_name_search():
    hits = GleifClient().search("Telefonica SA", 5)
    assert any(h["id"] == "549300EEJH4FEPDBBR25" for h in hits)
