CHILD, PARENT = "5067006V17V2546PTO87", "549300EEJH4FEPDBBR25"


def ingest(client, h, inv, **body):
    return client.post(f"/api/investigations/{inv}/ingest/gleif", json=body, headers=h)


def test_ingest_child_with_parent_chain(client, analyst, inv):
    r = ingest(client, analyst, inv, lei=CHILD)
    assert r.status_code == 200, r.text
    assert r.json()["parents"] == {"direct": PARENT, "ultimate": PARENT}
    claims = client.get(f"/api/investigations/{inv}/claims", headers=analyst).json()
    assert claims and all(c["status"] == "verified" and c["evidence"] for c in claims)
    assert any("BE-terna Automation AG" in c["text"] for c in claims)
    ev = client.get(f"/api/investigations/{inv}/evidence", headers=analyst).json()
    assert all(e["reference"].startswith("https://") and e["retrieved_at"] for e in ev)
    assert any(e["data_date"] for e in ev)
    parent = client.get("/api/entities/search", params={"q": "Telefonica"}, headers=analyst).json()[0]["entity"]
    assert parent["lei"] == PARENT
    own = client.get(f"/api/entities/{parent['id']}/ownerships", headers=analyst).json()
    assert {o["relation_type"] for o in own} == {"IS_DIRECTLY_CONSOLIDATED_BY", "IS_ULTIMATELY_CONSOLIDATED_BY"}
    assert all(o["percentage"] is None and o["evidence_id"] for o in own)  # GLEIF gives no percentage: never invented


def test_ingest_is_idempotent(client, analyst, inv):
    ingest(client, analyst, inv, lei=CHILD)
    n = len(client.get(f"/api/investigations/{inv}/claims", headers=analyst).json())
    r = ingest(client, analyst, inv, lei=CHILD)
    assert r.json()["new_claims"] == 0
    assert len(client.get(f"/api/investigations/{inv}/claims", headers=analyst).json()) == n
    assert len(client.get("/api/entities", headers=analyst).json()) == 2


def test_missing_parent_becomes_missing_claim_with_evidence(client, analyst, inv):
    ingest(client, analyst, inv, lei=PARENT)
    missing = client.get(f"/api/investigations/{inv}/claims", params={"status": "missing"}, headers=analyst).json()
    assert len(missing) == 2 and all("NON_CONSOLIDATING" in c["text"] and c["evidence"] for c in missing)


def test_ingest_by_name(client, analyst, inv):
    r = ingest(client, analyst, inv, name="BE-terna Automation AG")
    assert r.status_code == 200 and r.json()["lei"] == CHILD


def test_ingest_errors(client, analyst, viewer, inv):
    assert ingest(client, analyst, inv, lei="00000000000000000000").status_code == 404
    assert ingest(client, analyst, inv, lei="SHORT").status_code == 422
    assert ingest(client, analyst, inv).status_code == 422
    assert ingest(client, analyst, inv, name="Zzzz Qqqq Unrelated").status_code == 404
    assert ingest(client, viewer, inv, lei=CHILD).status_code == 403
    assert ingest(client, analyst, 9999, lei=CHILD).status_code == 404


def test_gleif_down_is_502(client, analyst, inv):
    import httpx

    from app.main import app
    from app.routers.gleif import get_gleif_client
    from app.services.gleif import GleifClient
    app.dependency_overrides[get_gleif_client] = lambda: GleifClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    assert ingest(client, analyst, inv, lei=CHILD).status_code == 502


def test_inactive_lapsed_entity_yields_evidence_backed_risks(client, analyst, inv):
    """Variant of the REAL recorded BE-terna record with status fields altered, to exercise the risk rules."""
    import json

    import httpx

    from app.main import app
    from app.routers.gleif import get_gleif_client
    from app.services.gleif import GleifClient
    from tests.conftest import FIXTURES, fixture_transport

    base = fixture_transport()

    def handler(req):
        if req.url.path.endswith("/lei-records/" + CHILD):
            d = json.loads((FIXTURES / f"lei-records__{CHILD}.json").read_text(encoding="utf-8"))
            d["data"]["attributes"]["entity"]["status"] = "INACTIVE"
            d["data"]["attributes"]["registration"]["status"] = "LAPSED"
            d["data"]["attributes"]["registration"]["corroborationLevel"] = "PARTIALLY_CORROBORATED"
            return httpx.Response(200, json=d)
        return base.handle_request(req)

    app.dependency_overrides[get_gleif_client] = lambda: GleifClient(transport=httpx.MockTransport(handler))
    assert ingest(client, analyst, inv, lei=CHILD).status_code == 200
    risks = client.get(f"/api/investigations/{inv}/risks", headers=analyst).json()
    assert {r["category"]: r["severity"] for r in risks} == {"entity_status": "high", "lei_registration": "medium", "weak_corroboration": "low"}
    assert all(r["evidence"] for r in risks)


def test_reingest_attaches_fresh_evidence_to_existing_claims(client, analyst, inv):
    ingest(client, analyst, inv, lei=CHILD)
    ingest(client, analyst, inv, lei=CHILD)
    claims = client.get(f"/api/investigations/{inv}/claims", headers=analyst).json()
    assert all(len(c["evidence"]) == 2 for c in claims)
