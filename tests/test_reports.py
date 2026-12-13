import httpx
import pytest

from app.config import get_settings
from app.services import ai


def build(client, h, inv):
    e = client.post(f"/api/investigations/{inv}/evidence", json={"source": "Registry", "reference": "https://example.org/r"}, headers=h).json()["id"]
    client.post(f"/api/investigations/{inv}/claims", json={"text": "VERIFIED-FACT", "status": "verified", "evidence_ids": [e]}, headers=h)
    client.post(f"/api/investigations/{inv}/claims", json={"text": "UNVERIFIED-RUMOUR", "status": "unverified"}, headers=h)
    client.post(f"/api/investigations/{inv}/claims", json={"text": "INFERRED-LINK", "status": "inference"}, headers=h)
    client.post(f"/api/investigations/{inv}/claims", json={"text": "MISSING-ACCOUNTS", "status": "missing"}, headers=h)
    client.post(f"/api/investigations/{inv}/risks", json={"category": "pep", "severity": "high", "description": "RISK-DESC", "evidence_ids": [e]}, headers=h)


def section(md: str, title: str) -> str:
    return md.split(title, 1)[1].split("\n## ", 1)[0]


def test_report_sections_are_separated(client, analyst, inv):
    build(client, analyst, inv)
    r = client.post(f"/api/investigations/{inv}/reports", headers=analyst)
    assert r.status_code == 201 and r.json()["status"] == "draft" and r.json()["ai_status"] == "unavailable"
    md = client.get(f"/api/reports/{r.json()['id']}", headers=analyst).json()["markdown"]
    assert "VERIFIED-FACT" in section(md, "## 1. Verified") and "UNVERIFIED-RUMOUR" not in section(md, "## 1. Verified")
    assert "UNVERIFIED-RUMOUR" in section(md, "## 2. Unverified")
    assert "INFERRED-LINK" in section(md, "## 3. Inferences")
    assert "MISSING-ACCOUNTS" in section(md, "## 4. Missing")
    assert "RISK-DESC" in section(md, "## 6. Risk") and "[E1]" in section(md, "## 6. Risk")
    assert "AI summary not available" in md


def test_html_report_escapes_user_text(client, analyst, inv):
    client.post(f"/api/investigations/{inv}/claims", json={"text": "<script>alert(1)</script>"}, headers=analyst)
    rid = client.post(f"/api/investigations/{inv}/reports", headers=analyst).json()["id"]
    html = client.get(f"/api/reports/{rid}/html", headers=analyst)
    assert html.headers["content-type"].startswith("text/html") and "<script>alert" not in html.text and "&lt;script&gt;" in html.text


def test_approval_flow_and_roles(client, analyst, viewer, admin, inv):
    rid = client.post(f"/api/investigations/{inv}/reports", headers=analyst).json()["id"]
    assert client.post(f"/api/reports/{rid}/approve", headers=viewer).status_code == 403
    assert client.post(f"/api/reports/{rid}/approve").status_code == 401
    ok = client.post(f"/api/reports/{rid}/approve", headers=analyst)
    assert ok.status_code == 200 and ok.json()["status"] == "approved" and ok.json()["approved_by"]
    assert client.post(f"/api/reports/{rid}/approve", headers=admin).status_code == 409
    assert client.post("/api/reports/9999/approve", headers=admin).status_code == 404
    acts = [a["action"] for a in client.get(f"/api/investigations/{inv}/audit", headers=viewer).json()]
    assert acts.count("approve_report") == 1 and "generate_report" in acts and acts[0] == "create_investigation"


def test_report_versions_increment(client, analyst, inv):
    v = [client.post(f"/api/investigations/{inv}/reports", headers=analyst).json()["version"] for _ in range(2)]
    assert v == [1, 2]


def test_ai_enabled_output_is_labelled_inference(client, analyst, inv, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "test-key")
    monkeypatch.setattr(s, "anthropic_model", "test-model")
    monkeypatch.setattr(ai, "summarize", lambda facts: "AI-TEXT")
    r = client.post(f"/api/investigations/{inv}/reports", headers=analyst).json()
    md = client.get(f"/api/reports/{r['id']}", headers=analyst).json()["markdown"]
    assert r["ai_status"] == "generated" and "AI-TEXT" in section(md, "## 7. AI summary") and "INFERENCE" in md


def test_ai_failure_degrades_explicitly(client, analyst, inv, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "test-key")
    monkeypatch.setattr(s, "anthropic_model", "test-model")
    def boom(facts):
        raise ai.AiError("HTTPStatusError")
    monkeypatch.setattr(ai, "summarize", boom)
    r = client.post(f"/api/investigations/{inv}/reports", headers=analyst).json()
    assert r["ai_status"] == "failed"


def test_ai_client_request_shape(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "test-key")
    monkeypatch.setattr(s, "anthropic_model", "test-model")
    seen = {}
    def handler(req):
        seen["h"], seen["b"] = req.headers, req.read()
        return httpx.Response(200, json={"content": [{"type": "text", "text": "summary"}]})
    assert ai.summarize("facts", httpx.MockTransport(handler)) == "summary"
    assert seen["h"]["x-api-key"] == "test-key" and b"test-model" in seen["b"]
    with pytest.raises(ai.AiError):
        ai.summarize("facts", httpx.MockTransport(lambda r: httpx.Response(500)))
