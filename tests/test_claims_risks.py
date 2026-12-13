def evidence(client, h, inv, **kw):
    body = {"source": "Company register", "reference": "https://example.org/doc", **kw}
    r = client.post(f"/api/investigations/{inv}/evidence", json=body, headers=h)
    assert r.status_code == 201
    return r.json()["id"]


def test_verified_claim_requires_evidence(client, analyst, inv):
    url = f"/api/investigations/{inv}/claims"
    assert client.post(url, json={"text": "X owns Y", "status": "verified"}, headers=analyst).status_code == 422
    e = evidence(client, analyst, inv, data_date="2024-05-01T00:00:00Z")
    r = client.post(url, json={"text": "X owns Y", "status": "verified", "evidence_ids": [e]}, headers=analyst)
    assert r.status_code == 201 and r.json()["evidence"][0]["data_date"].startswith("2024-05-01")


def test_all_four_statuses_and_invalid(client, analyst, inv):
    url = f"/api/investigations/{inv}/claims"
    for s in ("unverified", "inference", "missing"):
        assert client.post(url, json={"text": s, "status": s}, headers=analyst).status_code == 201
    assert client.post(url, json={"text": "t", "status": "maybe"}, headers=analyst).status_code == 422


def test_patch_to_verified_needs_evidence_and_is_audited(client, analyst, inv):
    c = client.post(f"/api/investigations/{inv}/claims", json={"text": "t"}, headers=analyst).json()["id"]
    assert client.patch(f"/api/claims/{c}", json={"status": "verified"}, headers=analyst).status_code == 422
    e = evidence(client, analyst, inv)
    r = client.patch(f"/api/claims/{c}", json={"status": "verified", "evidence_ids": [e]}, headers=analyst)
    assert r.status_code == 200 and r.json()["status"] == "verified"
    acts = [a["action"] for a in client.get(f"/api/investigations/{inv}/audit", headers=analyst).json()]
    assert "change_claim_status" in acts
    assert client.patch("/api/claims/9999", json={"status": "missing"}, headers=analyst).status_code == 404


def test_risk_signal_requires_evidence(client, analyst, inv):
    url = f"/api/investigations/{inv}/risks"
    base = {"category": "sanctions", "severity": "high", "description": "d"}
    assert client.post(url, json=base, headers=analyst).status_code == 422
    assert client.post(url, json={**base, "evidence_ids": []}, headers=analyst).status_code == 422
    assert client.post(url, json={**base, "evidence_ids": [12345]}, headers=analyst).status_code == 422
    e = evidence(client, analyst, inv)
    r = client.post(url, json={**base, "evidence_ids": [e]}, headers=analyst)
    assert r.status_code == 201 and r.json()["evidence"][0]["id"] == e


def test_evidence_from_other_investigation_rejected(client, analyst, inv):
    other = client.post("/api/investigations", json={"title": "other"}, headers=analyst).json()["id"]
    e = evidence(client, analyst, other)
    r = client.post(f"/api/investigations/{inv}/risks", json={"category": "c", "severity": "low", "description": "d", "evidence_ids": [e]}, headers=analyst)
    assert r.status_code == 422


def test_viewer_cannot_write_and_missing_investigation_404(client, analyst, viewer, inv):
    assert client.post(f"/api/investigations/{inv}/claims", json={"text": "t"}, headers=viewer).status_code == 403
    assert client.post("/api/investigations/9999/claims", json={"text": "t"}, headers=analyst).status_code == 404
    assert client.get("/api/investigations/9999", headers=viewer).status_code == 404
