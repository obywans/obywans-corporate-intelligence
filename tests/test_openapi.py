def test_openapi_has_metadata_summaries_and_bearer_scheme(client):
    spec = client.get("/openapi.json").json()
    assert spec["info"]["title"] == "Verbatix Corporate Intelligence" and spec["info"]["version"] == "0.2.1" and spec["info"]["description"]
    assert all(op.get("summary") for path in spec["paths"].values() for op in path.values())
    scheme = spec["components"]["securitySchemes"]["HTTPBearer"]
    assert scheme["type"] == "http" and scheme["scheme"] == "bearer" and scheme["bearerFormat"] == "JWT"
