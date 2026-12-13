"""MCP server tests: a real MCP client session in memory, the real FastAPI app (ASGI transport) and the real PostgreSQL test database."""
import asyncio
import json

import httpx
from mcp import Client

from app.main import app
from verbatix_ci_mcp.client import ApiClient
from verbatix_ci_mcp.server import build_server

CHILD = "5067006V17V2546PTO87"
EXPECTED_TOOLS = {"search_entities", "resolve_entity", "get_entity", "list_investigations", "create_investigation", "search_gleif",
                  "ingest_gleif", "list_claims", "list_risks", "list_evidence", "generate_report", "get_report"}


def api(token: str = "", email: str = "", password: str = "") -> ApiClient:
    return ApiClient("http://test", token, email, password, transport=httpx.ASGITransport(app=app))


def token_of(headers: dict) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


def run(api_client: ApiClient, *calls: tuple[str, dict]):
    """Open one MCP session, run the calls in order, return (is_error, parsed payload or message) per call."""
    async def go():
        out = []
        async with Client(build_server(api_client)) as c:
            for name, args in calls:
                r = await c.call_tool(name, args)
                text = r.content[0].text
                out.append((r.is_error, text if r.is_error else json.loads(text)))
        return out
    return asyncio.run(go())


def one(api_client, name, args=None):
    return run(api_client, (name, args or {}))[0]


def test_lists_exactly_the_safe_tools(client):
    async def go():
        async with Client(build_server(api("x"))) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(go())
    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert all(t.description and t.input_schema["type"] == "object" for t in tools)
    names = " ".join(t.name for t in tools)
    assert "approve" not in names and "user" not in names  # human gates and admin work are not exposed


def test_full_flow_with_every_tool(client, analyst):
    a = api(token_of(analyst))
    steps = run(a,
                ("create_investigation", {"title": "MCP case", "description": "via MCP"}),
                ("list_investigations", {}),
                ("search_gleif", {"name": "BE-terna"}),
                ("ingest_gleif", {"investigation_id": 1, "lei": CHILD}),
                ("list_claims", {"investigation_id": 1}),
                ("list_claims", {"investigation_id": 1, "status": "missing"}),
                ("list_risks", {"investigation_id": 1}),
                ("list_evidence", {"investigation_id": 1}),
                ("search_entities", {"q": "Telefonica"}),
                ("resolve_entity", {"name": "BE-terna Automation AG", "kind": "company"}),
                ("get_entity", {"entity_id": 1}),
                ("generate_report", {"investigation_id": 1}),
                ("get_report", {"report_id": 1}))
    assert not any(err for err, _ in steps), steps
    create, listing, gleif, ingest, claims, missing, risks, evidence, search, resolve, entity, gen, rep = (p for _, p in steps)
    listing, gleif, claims, missing, risks, evidence, search, resolve = (p["results"] for p in (listing, gleif, claims, missing, risks, evidence, search, resolve))
    assert create["title"] == "MCP case" and listing[0]["id"] == 1
    assert gleif and gleif[0]["lei"]
    assert ingest["parents"]["direct"]
    assert claims and all(c["status"] == "verified" for c in claims) and missing == []
    assert isinstance(risks, list) and evidence and all(e["reference"] for e in evidence)
    assert search and search[0]["entity"]["lei"] and resolve[0]["decision"] == "match"
    assert entity["id"] == 1
    assert gen["status"] == "draft" and rep["status"] == "draft" and rep["markdown"]


def test_password_login_and_refresh_on_401(client, admin):
    ok = one(api(email="admin@example.com", password="correct-horse-battery"), "list_investigations")
    assert ok == (False, {"results": []})
    stale = api("not-a-valid-token", "admin@example.com", "correct-horse-battery")  # 401 -> log in again -> retry
    assert one(stale, "list_investigations") == (False, {"results": []})


def test_auth_failures(client, admin):
    err, msg = one(api("garbage"), "list_investigations")
    assert err and "Not authenticated" in msg
    err, msg = one(api(email="admin@example.com", password="wrong-password-123"), "list_investigations")
    assert err and "Login failed" in msg and "wrong-password-123" not in msg


def test_unreachable_api_gives_clear_error():
    dead = ApiClient("http://127.0.0.1:9", "t")
    err, msg = one(dead, "list_investigations")
    assert err and "Cannot reach the Verbatix API" in msg


def test_viewer_can_read_but_not_write(client, viewer, analyst):
    v = token_of(viewer)
    assert one(api(v), "list_investigations") == (False, {"results": []})
    for name, args in [("create_investigation", {"title": "x"}), ("generate_report", {"investigation_id": 1}),
                       ("ingest_gleif", {"investigation_id": 1, "lei": CHILD})]:
        err, msg = one(api(v), name, args)
        assert err and "Permission denied" in msg, (name, msg)


def test_not_found_and_validation_errors(client, analyst):
    a = token_of(analyst)
    err, msg = one(api(a), "get_report", {"report_id": 999})
    assert err and "Not found" in msg and "999" in msg
    err, msg = one(api(a), "get_entity", {"entity_id": 999})
    assert err and "Not found" in msg
    err, msg = one(api(a), "ingest_gleif", {"investigation_id": 1})  # neither lei nor name
    assert err and "exactly one" in msg
    err, msg = one(api(a), "ingest_gleif", {"investigation_id": 1, "lei": "SHORT"})  # fails the tool input schema
    assert err
    err, msg = one(api(a), "ingest_gleif", {"investigation_id": 999, "lei": CHILD})
    assert err and "Not found" in msg


def test_report_is_never_approved_by_a_tool(client, analyst):
    a = api(token_of(analyst))
    run(a, ("create_investigation", {"title": "t"}))
    (_, rep), = run(a, ("generate_report", {"investigation_id": 1}))
    assert rep["status"] == "draft" and rep["approved_by"] is None
