# AI platforms

Two routes connect an AI platform to this API: the OpenAPI spec and the MCP server.

## Route 1: OpenAPI spec (HTTP tool or action)

The API serves its spec at `/openapi.json` (for example `http://localhost:8000/openapi.json`). The spec has a title, a description, the version, a summary for each operation and a Bearer security scheme.

Use it in any platform that imports OpenAPI as an HTTP tool or action:

1. Give the platform the URL of `/openapi.json`, or paste the file.
2. Set the server URL to the public address of your API.
3. Set authentication to "Bearer token" (HTTP, scheme `bearer`).
4. Create the token as shown below and paste it into the platform.

The platform must reach your API over the network. A `localhost` address works only for tools that run on your own computer.

### Authentication flow

1. Send `POST /api/auth/login` with `{"email": "...", "password": "..."}`.
2. The reply has `access_token`. The token lives `ACCESS_TOKEN_MINUTES` minutes (default 60).
3. Send `Authorization: Bearer <access_token>` on every other request. Only `/health` and the login route need no token.
4. A `401` means the token is missing or expired. Log in again.
5. A `403` means the role is too low. Writes need the analyst or admin role. Viewers can read only.

Use a dedicated user for each AI platform. Give it the lowest role that does the job. The viewer role is enough for read-only use.

## Route 2: MCP server

The package `verbatix_ci_mcp` is an MCP server with the stdio transport. It is a thin client of the REST API. It holds no data and no database access.

Install:

```bash
pip install ".[mcp]"        # from a checkout of this repository
```

The install adds the command `verbatix-ci-mcp`.

Configuration, all by environment variable:

| Variable | Meaning |
|---|---|
| `VERBATIX_API_URL` | API base URL. Default `http://localhost:8000` |
| `VERBATIX_API_TOKEN` | A Bearer token. Use this or the email and password pair |
| `VERBATIX_API_EMAIL`, `VERBATIX_API_PASSWORD` | The server logs in once, and again after a `401` |

The server never writes the password or the token to its output.

Generic MCP client configuration:

```json
{
  "mcpServers": {
    "verbatix": {
      "command": "verbatix-ci-mcp",
      "env": {
        "VERBATIX_API_URL": "http://localhost:8000",
        "VERBATIX_API_EMAIL": "ai-reader@example.com",
        "VERBATIX_API_PASSWORD": "replace-with-the-real-password"
      }
    }
  }
}
```

If the command is not on the client's PATH, give the full path to the executable in the virtual environment.

### Tools

| Tool | API route | Writes |
|---|---|---|
| `search_entities` | `GET /api/entities/search` | no |
| `resolve_entity` | `POST /api/entities/resolve` | no |
| `get_entity` | `GET /api/entities/{id}` | no |
| `list_investigations` | `GET /api/investigations` | no |
| `create_investigation` | `POST /api/investigations` | yes |
| `search_gleif` | `GET /api/gleif/search` | no |
| `ingest_gleif` | `POST /api/investigations/{id}/ingest/gleif` | yes |
| `list_claims`, `list_risks`, `list_evidence` | `GET /api/investigations/{id}/...` | no |
| `generate_report` | `POST /api/investigations/{id}/reports` | yes, DRAFT only |
| `get_report` | `GET /api/reports/{id}` | no |

List results come back as `{"results": [...]}`. HTTP errors become short tool errors: not authenticated, permission denied, not found, conflict, invalid input, upstream registry error, API unreachable.

### What the MCP server deliberately does not do

- It does not approve reports. Approval is a human step. `POST /api/reports/{id}/approve` has no tool. A report made through MCP stays a draft.
- It does not manage users. It has no tool for `/api/users`.
- It does not delete anything. The API has no delete route, and the server adds none.
- It does not create claims, risks, evidence, documents or ownership links by hand. Only GLEIF ingestion creates them, and every item keeps its evidence.
- It does not change claim status.

These limits live in the tool list, not in the API. A user with an analyst token can still call the approve route over plain HTTP. For an AI platform, create a viewer user, or an analyst user if it must write. Do not give it an admin token.

### Limits

- Transport is stdio only. There is no hosted endpoint and no HTTP transport.
- The server was tested with the official MCP Python SDK client only. See `docs/VERIFICATION.md`.
