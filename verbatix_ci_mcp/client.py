"""Thin async HTTP client for the REST API. Maps HTTP failures to short messages. Never logs credentials."""

import os

import httpx
from mcp.server.mcpserver.exceptions import ToolError


class ApiClient:
    def __init__(self, base_url: str, token: str = "", email: str = "", password: str = "", transport: httpx.AsyncBaseTransport | None = None):
        self._token, self._email, self._password = token, email, password
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), transport=transport, timeout=60.0)

    @classmethod
    def from_env(cls) -> "ApiClient":
        env = os.environ
        c = cls(env.get("VERBATIX_API_URL", "http://localhost:8000"), env.get("VERBATIX_API_TOKEN", ""),
                env.get("VERBATIX_API_EMAIL", ""), env.get("VERBATIX_API_PASSWORD", ""))
        if not (c._token or (c._email and c._password)):
            raise SystemExit("Set VERBATIX_API_TOKEN, or VERBATIX_API_EMAIL and VERBATIX_API_PASSWORD.")
        return c

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _login(self) -> None:
        r = await self._http.post("/api/auth/login", json={"email": self._email, "password": self._password})
        if r.status_code != 200:
            raise ToolError(f"Login failed (HTTP {r.status_code}). Check VERBATIX_API_EMAIL and VERBATIX_API_PASSWORD.")
        self._token = r.json()["access_token"]

    async def request(self, method: str, path: str, *, params: dict | None = None, json: dict | None = None):
        params = {k: v for k, v in (params or {}).items() if v is not None}
        if not self._token and self._email:
            await self._login()
        for attempt in (1, 2):
            try:
                r = await self._http.request(method, path, params=params, json=json, headers={"Authorization": f"Bearer {self._token}"})
            except httpx.HTTPError as e:
                raise ToolError(f"Cannot reach the Verbatix API at {self._http.base_url}: {type(e).__name__}") from None
            if r.status_code == 401 and attempt == 1 and self._email and self._password:
                await self._login()  # token expired: log in once more, then retry
                continue
            break
        if r.status_code >= 400:
            raise ToolError(_message(r))
        data = r.json()
        return {"results": data} if isinstance(data, list) else data  # MCP splits a bare list into many blocks


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return r.text[:200]
    if isinstance(d, list):  # pydantic validation errors
        return "; ".join(f"{'.'.join(str(p) for p in e.get('loc', [])[1:])}: {e.get('msg')}" for e in d)
    return str(d)


def _message(r: httpx.Response) -> str:
    d, s = _detail(r), r.status_code
    if s == 401:
        return "Not authenticated: the token is missing, invalid or expired. Set a valid VERBATIX_API_TOKEN, or email and password."
    if s == 403:
        return f"Permission denied: {d}. The API user lacks the role this tool needs."
    if s == 404:
        return f"Not found: {d}"
    if s == 409:
        return f"Conflict: {d}"
    if s == 422:
        return f"Invalid input: {d}"
    if s == 502:
        return f"Upstream registry error: {d}"
    return f"API error (HTTP {s}): {d}"
