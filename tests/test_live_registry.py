"""Hits the REAL ARES and KRS services (large public companies only). Run with: pytest -m live"""
import pytest

pytestmark = pytest.mark.live


def _ingest(analyst, country, rid):
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        inv = c.post("/api/investigations", json={"title": "live"}, headers=analyst).json()["id"]
        r = c.post(f"/api/investigations/{inv}/ingest/registry", json={"country": country, "registration_id": rid}, headers=analyst)
        assert r.status_code == 200, r.text
        return r.json(), c.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()


def test_live_cz_ares_ingest(analyst):
    r, ev = _ingest(analyst, "CZ", "00177041")
    assert r["found"] and "koda Auto" in r["name"] and r["status"] == "active"
    assert all(e["reference"].startswith("https://ares.gov.cz/") and e["data_date"] for e in ev)


def test_live_cz_ares_search():
    from app.config import get_settings
    from app.services.registry import CzAres
    assert any(c.registration_id == "00177041" for c in CzAres(get_settings().ares_base_url).search("ŠKODA AUTO a.s.", 5))


def test_live_pl_krs_ingest(analyst):
    r, ev = _ingest(analyst, "PL", "0000028860")
    assert r["found"] and "ORLEN" in r["name"]
    assert all(e["reference"].startswith("https://api-krs.ms.gov.pl/") and e["data_date"] for e in ev)
