"""Registry connectors (CZ ARES, PL KRS). Responses are REAL recordings of ICO 00177041 (a large public company) and KRS 0000028860;
the KRS fixture is cut down to the company block (dzial1) because the full extract lists natural persons with PESEL numbers; only the cut-down file was kept."""
import json

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from app.db import SessionLocal, engine
from app.models import Entity
from app.services.registry import CzAres, PlKrs, registration_key
from tests.conftest import REG_FIXTURES, ROOT, registry_transport, use_registries

CZ, PL = "00177041", "0000028860"
CHILD = "5067006V17V2546PTO87"


def reg(client, h, inv, country, rid):
    return client.post(f"/api/investigations/{inv}/ingest/registry", json={"country": country, "registration_id": rid}, headers=h)


def claims(client, h, inv, **p):
    return client.get(f"/api/investigations/{inv}/claims", params=p, headers=h).json()


def load(name):
    return json.loads((REG_FIXTURES / name).read_text(encoding="utf-8"))


def test_cz_happy_path(client, analyst, inv):
    r = reg(client, analyst, inv, "CZ", CZ)
    assert r.status_code == 200, r.text
    assert r.json()["found"] and r.json()["status"] == "active" and r.json()["name"] == "Škoda Auto a.s."
    cl = claims(client, analyst, inv)
    assert cl and all(c["status"] == "verified" and c["evidence"] for c in cl)
    assert any("Mladá Boleslav" in c["text"] for c in cl) and any("1990-11-20" in c["text"] for c in cl)
    ev = client.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()[0]
    assert ev["reference"].endswith("/ekonomicke-subjekty/" + CZ) and ev["retrieved_at"] and ev["data_date"].startswith("2026-10-20")
    ent = client.get("/api/entities", headers=analyst).json()
    assert len(ent) == 1 and ent[0]["lei"] is None and client.get(f"/api/investigations/{inv}", headers=analyst).json()["subject_entity_id"] == ent[0]["id"]
    assert [a["action"] for a in client.get(f"/api/investigations/{inv}/audit", headers=analyst).json()][-1] == "ingest_registry"
    assert client.get(f"/api/investigations/{inv}/risks", headers=analyst).json() == []


def test_pl_happy_path_stores_no_natural_person_data(client, analyst, inv):
    r = reg(client, analyst, inv, "PL", PL)
    assert r.status_code == 200, r.text
    cl = claims(client, analyst, inv)
    assert any("ORLEN SPÓŁKA AKCYJNA" in c["text"] for c in cl) and any("SPÓŁKA AKCYJNA" in c["text"] and "Legal form" in c["text"] for c in cl)
    assert all(c["status"] == "verified" for c in cl)
    ev = client.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()
    assert ev[0]["data_date"].startswith("2026-11-30") and "rejestr=P" in ev[0]["reference"]
    blob = json.dumps([cl, ev, client.get("/api/entities", headers=analyst).json()], ensure_ascii=False).lower()
    assert "pesel" not in blob and "nazwisko" not in blob and "imiona" not in blob


def test_pl_association_register_is_tried_after_entrepreneurs(client, analyst, inv):
    # the recorded record is served under rejestr=S only, as the real API does for a KRS number of the association register
    body = load("pl_krs_0000028860.json")
    def handler(req):
        if req.url.params.get("rejestr") == "S":
            return httpx.Response(200, json=body)
        return httpx.Response(404, json=load("pl_notfound.json"))
    use_registries(httpx.MockTransport(handler))
    r = reg(client, analyst, inv, "PL", PL)
    assert r.json()["found"] and "rejestr=S" in r.json()["source"]


def test_reingest_does_not_duplicate(client, analyst, inv):
    reg(client, analyst, inv, "CZ", CZ)
    n = len(claims(client, analyst, inv))
    r = reg(client, analyst, inv, "CZ", "CZ 177041")  # same key after normalisation
    assert r.json()["new_claims"] == 1  # only the unverified "supplied as" note is new
    assert len(client.get("/api/entities", headers=analyst).json()) == 1
    assert len(claims(client, analyst, inv)) == n + 1
    assert all(len(c["evidence"]) == 2 for c in claims(client, analyst, inv, status="verified"))


def test_unverified_claim_records_what_the_user_typed(client, analyst, inv):
    reg(client, analyst, inv, "PL", "KRS 28860")
    u = claims(client, analyst, inv, status="unverified")
    assert len(u) == 1 and "KRS 28860" in u[0]["text"] and PL in u[0]["text"]


def gleif_cz_transport():
    """GLEIF record of the real recorded BE-terna entity, edited so jurisdiction, country and registeredAs point at ICO 177041
    (a crafted variant: the recorded GLEIF fixtures hold no Czech or Polish entity). Everything else is the real recording."""
    from tests.conftest import FIXTURES, fixture_transport
    base = fixture_transport()
    def handler(req):
        if req.url.path.endswith("/lei-records/" + CHILD):
            d = json.loads((FIXTURES / f"lei-records__{CHILD}.json").read_text(encoding="utf-8"))
            e = d["data"]["attributes"]["entity"]
            e["jurisdiction"], e["registeredAs"], e["legalAddress"]["country"] = "CZ", "177041", "CZ"
            return httpx.Response(200, json=d)
        return base.handle_request(req)
    return httpx.MockTransport(handler)


def use_gleif(transport):
    from app.main import app
    from app.routers.gleif import get_gleif_client
    from app.services.gleif import GleifClient
    app.dependency_overrides[get_gleif_client] = lambda: GleifClient(transport=transport)


def test_registry_ingest_attaches_to_existing_gleif_entity(client, analyst, inv):
    use_gleif(gleif_cz_transport())
    client.post(f"/api/investigations/{inv}/ingest/gleif", json={"lei": CHILD}, headers=analyst)
    n_ent = len(client.get("/api/entities", headers=analyst).json())
    r = reg(client, analyst, inv, "CZ", CZ)
    assert r.json()["merged_with_lei"] == CHILD
    ents = client.get("/api/entities", headers=analyst).json()
    assert len(ents) == n_ent
    gl = next(e for e in ents if e["lei"] == CHILD)
    assert gl["name"] == "BE-terna Automation AG"  # GLEIF's own fields are not overwritten
    ev = client.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()
    assert any(e["entity_id"] == gl["id"] and "ARES" in e["source"] for e in ev)


def test_gleif_ingest_after_registry_reuses_the_registry_entity(client, analyst, inv):
    reg(client, analyst, inv, "CZ", CZ)
    use_gleif(gleif_cz_transport())
    client.post(f"/api/investigations/{inv}/ingest/gleif", json={"lei": CHILD}, headers=analyst)
    ents = [e for e in client.get("/api/entities", headers=analyst).json() if e["country"] == "CZ"]
    assert len(ents) == 1 and ents[0]["lei"] == CHILD


def test_ambiguous_matches_are_not_merged_and_get_an_inference_claim(client, analyst, inv):
    with SessionLocal() as db:  # two rows from before registration_key existed, same number
        for n in ("Alpha s.r.o.", "Beta s.r.o."):
            db.add(Entity(kind="company", name=n, normalized_name=n.lower(), country="CZ", registration_id="177041", attributes={}))
        db.commit()
    reg(client, analyst, inv, "CZ", CZ)
    ents = client.get("/api/entities", headers=analyst).json()
    assert len(ents) == 3
    inf = claims(client, analyst, inv, status="inference")
    assert len(inf) == 1 and "Several existing entities" in inf[0]["text"] and "not merged" in inf[0]["text"]
    reg(client, analyst, inv, "CZ", CZ)  # re-ingest reuses the registry entity, no fourth row
    assert len(client.get("/api/entities", headers=analyst).json()) == 3


def test_name_only_match_is_not_merged(client, analyst, inv):
    client.post("/api/entities", json={"kind": "company", "name": "Škoda Auto a.s.", "country": "CZ"}, headers=analyst)
    reg(client, analyst, inv, "CZ", CZ)
    assert len(client.get("/api/entities", headers=analyst).json()) == 2
    inf = claims(client, analyst, inv, status="inference")
    assert len(inf) == 1 and "similar name" in inf[0]["text"] and "no matching registration number" in inf[0]["text"]


@pytest.mark.parametrize("country,rid", [("CZ", "99999999"), ("PL", "1")])
def test_not_found_is_a_missing_claim_not_an_error(client, analyst, inv, country, rid):
    r = reg(client, analyst, inv, country, rid)
    assert r.status_code == 200 and r.json()["found"] is False
    m = claims(client, analyst, inv, status="missing")
    assert len(m) == 1 and "no record" in m[0]["text"] and m[0]["evidence"] and m[0]["entity_id"] is None
    assert client.get("/api/entities", headers=analyst).json() == []


def test_cz_dissolved_becomes_risk_signal(client, analyst, inv):
    # CRAFTED: copy of the real recorded ARES record with the Register of Persons source state set to ZANIKLY (ceased), the value ARES gives ceased subjects
    d = load("cz_00177041.json")
    d["seznamRegistraci"]["stavZdrojeRos"] = "ZANIKLY"
    use_registries(registry_transport(cz_detail=d))
    assert reg(client, analyst, inv, "CZ", CZ).json()["status"] == "dissolved"
    risks = client.get(f"/api/investigations/{inv}/risks", headers=analyst).json()
    assert [(r["category"], r["severity"]) for r in risks] == [("registry_status", "high")] and risks[0]["evidence"]
    assert any("is dissolved" in c["text"] for c in claims(client, analyst, inv, status="verified"))


def test_cz_sole_trader_is_refused_and_not_stored(client, analyst, inv):
    # CRAFTED: copy of the real recorded ARES record with only pravniForma changed to 101 (sole trader), so no real person is in the fixtures
    d = load("cz_00177041.json")
    d["pravniForma"] = "101"
    use_registries(registry_transport(cz_detail=d))
    r = reg(client, analyst, inv, "CZ", CZ)
    assert r.status_code == 422 and "natural person" in r.text
    assert client.get("/api/entities", headers=analyst).json() == [] and claims(client, analyst, inv) == []
    s = load("cz_search.json")
    s["ekonomickeSubjekty"].append({**s["ekonomickeSubjekty"][0], "ico": "12345678", "pravniForma": "101"})
    use_registries(httpx.MockTransport(lambda req: httpx.Response(200, json=s)))
    assert [c["registration_id"] for c in client.get("/api/registry/CZ/search", params={"name": "skoda"}, headers=analyst).json()] == [CZ]


def test_pl_winding_up_section_becomes_risk_signal(client, analyst, inv):
    # CRAFTED: copy of the recorded KRS record with an invented liquidation entry in dzial6; the real key names are NOT verified
    d = load("pl_krs_0000028860.json")
    d["odpis"]["dane"]["dzial6"] = {"likwidacja": {"wpis": "test"}}
    use_registries(registry_transport(pl_record=d))
    assert reg(client, analyst, inv, "PL", PL).json()["status"] == "dissolved"
    assert [r["category"] for r in client.get(f"/api/investigations/{inv}/risks", headers=analyst).json()] == ["registry_status"]


def test_pl_status_is_unknown_when_nothing_signals_otherwise(client, analyst, inv):
    reg(client, analyst, inv, "PL", PL)
    assert not any("Status in" in c["text"] for c in claims(client, analyst, inv))


@pytest.mark.parametrize("handler", [lambda req: httpx.Response(503), lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")),
                                      lambda req: httpx.Response(200, text="not json")])
@pytest.mark.parametrize("country,rid", [("CZ", CZ), ("PL", PL)])
def test_registry_down_is_502(client, analyst, inv, handler, country, rid):
    use_registries(httpx.MockTransport(handler))
    assert reg(client, analyst, inv, country, rid).status_code == 502
    assert client.get("/api/entities", headers=analyst).json() == []


def test_pl_unexpected_layout_is_502(client, analyst, inv):
    use_registries(httpx.MockTransport(lambda req: httpx.Response(200, json={"odpis": {}})))
    assert reg(client, analyst, inv, "PL", PL).status_code == 502


def test_auth_roles_and_errors(client, analyst, viewer, inv):
    body = {"country": "CZ", "registration_id": CZ}
    assert client.post(f"/api/investigations/{inv}/ingest/registry", json=body).status_code == 401
    assert reg(client, viewer, inv, "CZ", CZ).status_code == 403
    assert client.get("/api/registry/CZ/search", params={"name": "skoda"}).status_code == 401
    r = reg(client, analyst, inv, "DE", "HRB 1")
    assert r.status_code == 422 and "CZ, PL" in r.text
    assert reg(client, analyst, inv, "CZ", "ABC").status_code == 422
    assert reg(client, analyst, inv, "PL", "12345678901").status_code == 422
    assert reg(client, analyst, 9999, "CZ", CZ).status_code == 404


def test_search_lists_candidates_and_stores_nothing(client, analyst, viewer):
    r = client.get("/api/registry/cz/search", params={"name": "ŠKODA AUTO a.s."}, headers=viewer)
    assert r.status_code == 200 and r.json()[0]["registration_id"] == CZ and r.json()[0]["status"] == "active"
    assert client.get("/api/entities", headers=viewer).json() == []


def test_search_unsupported_where_registry_has_no_name_search(client, analyst):
    r = client.get("/api/registry/PL/search", params={"name": "orlen"}, headers=analyst)
    assert r.status_code == 422 and "no search by name" in r.text
    r = client.get("/api/registry/FR/search", params={"name": "orlen"}, headers=analyst)
    assert r.status_code == 422 and "CZ, PL" in r.text


def test_cz_search_too_many_results_is_422(client, analyst):
    use_registries(httpx.MockTransport(lambda req: httpx.Response(400, json={"kod": "CHYBA_VSTUPU", "subKod": "VYSTUP_PRILIS_MNOHO_VYSLEDKU"})))
    assert client.get("/api/registry/CZ/search", params={"name": "ab"}, headers=analyst).status_code == 422


def test_normalisation():
    cz, pl = CzAres.normalize_id(CzAres, " cz 177041 "), PlKrs.normalize_id(PlKrs, "KRS 0000-028860")
    assert cz == "00177041" and pl == "0000028860" and PlKrs.normalize_id(PlKrs, "28860") == "0000028860"
    for bad in ("", "ABC", "123456789"):
        with pytest.raises(ValueError):
            CzAres.normalize_id(CzAres, bad)
    with pytest.raises(ValueError):
        PlKrs.normalize_id(PlKrs, "12345678901")
    assert registration_key("CZ", "0017 7041") == "CZ:00177041" and registration_key("pl", "28860") == "PL:0000028860"
    assert registration_key("DE", "HRB 118862") is None  # no adapter: a register number without its court is not unique
    assert registration_key("CZ", "garbage") is None and registration_key(None, "1") is None


def test_migration_0002_downgrades_and_upgrades_again():
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cols = lambda: {c["name"] for c in inspect(engine).get_columns("entities")}  # noqa: E731
    assert "registration_key" in cols()
    command.downgrade(cfg, "0001")
    assert "registration_key" not in cols()
    command.upgrade(cfg, "head")
    assert "registration_key" in cols()
    assert any(u["column_names"] == ["registration_key"] for u in inspect(engine).get_unique_constraints("entities"))
    with SessionLocal() as db:
        assert db.scalars(select(Entity)).all() == []
