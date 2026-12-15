"""MCP tools. Read tools plus a short list of write tools. No approval, user management or admin operation is exposed."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from verbatix_ci_mcp.client import ApiClient

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
InvId = Annotated[int, Field(description="Investigation id", ge=1)]


def build_server(api: ApiClient) -> MCPServer:
    mcp = MCPServer("verbatix-corporate-intelligence", version="0.3.3", instructions=(
        "Corporate due-diligence data. Every claim and risk points at evidence. Reports you generate are DRAFTS; "
        "only a human can approve them, outside this server."))

    @mcp.tool(annotations=READ)
    async def search_entities(q: Annotated[str, Field(min_length=1, max_length=300, description="Name to look for")],
                              country: Annotated[str | None, Field(description="ISO 2-letter country code filter")] = None) -> Any:
        """Fuzzy search of stored entities by name. Returns up to 10 candidates with score and decision (match or candidate)."""
        return await api.request("GET", "/api/entities/search", params={"q": q, "country": country})

    @mcp.tool(annotations=READ)
    async def resolve_entity(name: Annotated[str, Field(min_length=1, max_length=500)],
                             country: Annotated[str | None, Field(min_length=2, max_length=2, description="ISO 2-letter country code")] = None,
                             kind: Literal["company", "person"] | None = None) -> Any:
        """Resolve a name to stored entities. Returns scored candidates. Stores nothing."""
        return await api.request("POST", "/api/entities/resolve", json={"name": name, "country": country, "kind": kind})

    @mcp.tool(annotations=READ)
    async def get_entity(entity_id: Annotated[int, Field(ge=1)]) -> Any:
        """Get one stored entity by id."""
        return await api.request("GET", f"/api/entities/{entity_id}")

    @mcp.tool(annotations=READ)
    async def list_investigations() -> Any:
        """List all investigations."""
        return await api.request("GET", "/api/investigations")

    @mcp.tool(annotations=WRITE)
    async def create_investigation(title: Annotated[str, Field(min_length=1, max_length=300)], description: str = "",
                                   subject_entity_id: Annotated[int | None, Field(ge=1, description="Optional subject entity id")] = None) -> Any:
        """Create an investigation. Needs the analyst or admin role."""
        return await api.request("POST", "/api/investigations", json={"title": title, "description": description, "subject_entity_id": subject_entity_id})

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    async def search_gleif(name: Annotated[str, Field(min_length=2, max_length=300, description="Legal name to search in GLEIF")]) -> Any:
        """Live GLEIF search. Returns up to 10 LEI, legal name, country and status. Stores nothing."""
        return await api.request("GET", "/api/gleif/search", params={"name": name})

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    async def ingest_gleif(investigation_id: InvId,
                           lei: Annotated[str | None, Field(pattern="^[A-Za-z0-9]{20}$", description="20-character LEI")] = None,
                           name: Annotated[str | None, Field(min_length=2, max_length=300, description="Legal name; fuzzy match of 90+ only")] = None) -> Any:
        """Ingest a GLEIF record into an investigation: entities, evidence, verified claims, ownership links, risks.

        Give exactly one of lei or name. Needs the analyst or admin role.
        """
        if (lei is None) == (name is None):
            raise ToolError("Give exactly one of lei or name.")
        return await api.request("POST", f"/api/investigations/{investigation_id}/ingest/gleif", json={"lei": lei, "name": name})

    @mcp.tool(annotations=READ)
    async def list_claims(investigation_id: InvId,
                          status: Annotated[Literal["verified", "unverified", "inference", "missing"] | None, Field(description="Status filter")] = None) -> Any:
        """List the claims of an investigation. Each claim has a status and its evidence."""
        return await api.request("GET", f"/api/investigations/{investigation_id}/claims", params={"status": status})

    @mcp.tool(annotations=READ)
    async def list_risks(investigation_id: InvId) -> Any:
        """List the risk signals of an investigation. Each risk has its evidence."""
        return await api.request("GET", f"/api/investigations/{investigation_id}/risks")

    @mcp.tool(annotations=READ)
    async def list_evidence(investigation_id: InvId) -> Any:
        """List the evidence items of an investigation: source, reference, retrieval date, data date, excerpt."""
        return await api.request("GET", f"/api/investigations/{investigation_id}/evidence")

    @mcp.tool(annotations=WRITE)
    async def generate_report(investigation_id: InvId) -> Any:
        """Generate a new report version for an investigation.

        The report is a DRAFT. A human must approve it outside this server. Needs the analyst or admin role.
        """
        return await api.request("POST", f"/api/investigations/{investigation_id}/reports")

    @mcp.tool(annotations=READ)
    async def get_report(report_id: Annotated[int, Field(ge=1)]) -> Any:
        """Get a report with its status (draft or approved) and Markdown text."""
        return await api.request("GET", f"/api/reports/{report_id}")

    return mcp


def main() -> None:
    build_server(ApiClient.from_env()).run("stdio")  # the process exit closes the HTTP client


if __name__ == "__main__":
    main()
