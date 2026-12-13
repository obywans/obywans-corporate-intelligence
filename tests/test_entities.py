def mk(client, h, name, **kw):
    return client.post("/api/entities", json={"kind": "company", "name": name, **kw}, headers=h)


def test_create_and_get(client, analyst):
    r = mk(client, analyst, "Acme Holdings S.A.", country="es")
    assert r.status_code == 201 and r.json()["country"] == "ES"
    assert client.get(f"/api/entities/{r.json()['id']}", headers=analyst).json()["name"] == "Acme Holdings S.A."
    assert client.get("/api/entities/9999", headers=analyst).status_code == 404


def test_entity_resolution_blocks_duplicates_and_force_overrides(client, analyst):
    mk(client, analyst, "Acme Holdings S.A.", country="ES")
    dup = mk(client, analyst, "ACME HOLDINGS SA", country="ES")
    assert dup.status_code == 409 and dup.json()["detail"]["candidates"][0]["decision"] == "match"
    assert client.post("/api/entities?force=true", json={"kind": "company", "name": "ACME HOLDINGS SA"}, headers=analyst).status_code == 201


def test_search_ranks_similar_names(client, analyst):
    mk(client, analyst, "Globex Corporation", country="DE")
    mk(client, analyst, "Initech GmbH", country="DE")
    r = client.get("/api/entities/search", params={"q": "Globex Corp"}, headers=analyst).json()
    assert r and r[0]["entity"]["name"] == "Globex Corporation"
    assert all(c["entity"]["name"] != "Initech GmbH" for c in r)


def test_normalize_handles_accents_and_suffixes():
    from app.services.resolution import normalize
    assert normalize("Telefónica, S.A.") == normalize("TELEFONICA SA") == "telefonica"


def test_ownership_validation(client, analyst):
    a = mk(client, analyst, "Parent Alpha Ltd").json()["id"]
    b = mk(client, analyst, "Child Beta Ltd").json()["id"]
    ok = client.post("/api/ownerships", json={"owner_id": a, "owned_id": b, "percentage": "51.5", "as_of": "2024-01-31"}, headers=analyst)
    assert ok.status_code == 201 and ok.json()["percentage"] in ("51.50", "51.5")
    assert client.post("/api/ownerships", json={"owner_id": a, "owned_id": b}, headers=analyst).status_code == 409
    assert client.post("/api/ownerships", json={"owner_id": a, "owned_id": b, "percentage": 150, "relation_type": "X"}, headers=analyst).status_code == 422
    assert client.post("/api/ownerships", json={"owner_id": a, "owned_id": a, "relation_type": "Y"}, headers=analyst).status_code == 422
    assert client.post("/api/ownerships", json={"owner_id": a, "owned_id": 999, "relation_type": "Z"}, headers=analyst).status_code == 404
    assert len(client.get(f"/api/entities/{b}/ownerships", headers=analyst).json()) == 1
