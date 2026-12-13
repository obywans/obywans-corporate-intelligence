def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_and_me(client, admin):
    r = client.post("/api/auth/login", json={"email": "admin@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 200
    tok = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.json()["role"] == "admin"


def test_wrong_password_and_unknown_user_are_401(client, admin):
    assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope"}).status_code == 401


def test_no_or_bad_token_is_401(client):
    assert client.get("/api/investigations").status_code == 401
    assert client.get("/api/investigations", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_password_is_hashed(client, admin):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        h = db.scalar(select(User.password_hash))
    assert h.startswith("$2") and "correct-horse" not in h


def test_only_admin_manages_users(client, admin, analyst):
    body = {"email": "new@example.com", "password": "long-enough-pass", "role": "viewer"}
    assert client.post("/api/users", json=body, headers=analyst).status_code == 403
    assert client.post("/api/users", json=body, headers=admin).status_code == 201
    assert client.post("/api/users", json=body, headers=admin).status_code == 409
    assert client.post("/api/users", json={**body, "email": "x@example.com", "password": "short"}, headers=admin).status_code == 422
    assert client.post("/api/users", json={**body, "email": "y@example.com", "role": "root"}, headers=admin).status_code == 422


def test_viewer_cannot_write(client, viewer):
    assert client.post("/api/investigations", json={"title": "x"}, headers=viewer).status_code == 403
    assert client.get("/api/investigations", headers=viewer).status_code == 200


def test_ui_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Verbatix Corporate Intelligence" in r.text
