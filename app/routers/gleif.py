from fastapi import APIRouter, HTTPException, Query

from app.deps import CurrentUser
from app.services.gleif import GleifClient, GleifError

router = APIRouter(prefix="/api/gleif", tags=["gleif"])


def get_gleif_client() -> GleifClient:
    return GleifClient()


@router.get("/search")
def gleif_search(_: CurrentUser, name: str = Query(min_length=2, max_length=300)):
    """Live GLEIF full-text search; nothing is stored."""
    try:
        data = get_gleif_client().search(name, 10)
    except GleifError as e:
        raise HTTPException(502, str(e)) from None
    return [{"lei": d["id"], "name": d["attributes"]["entity"]["legalName"]["name"],
             "country": d["attributes"]["entity"]["legalAddress"]["country"],
             "status": d["attributes"]["entity"]["status"]} for d in data]
