from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.deps import CurrentUser
from app.services.registry import REGISTRIES, RegistryError, SearchNotSupported, build_registries

router = APIRouter(prefix="/api/registry", tags=["registry"])


def get_registries() -> dict:
    return build_registries()


def pick(registries: dict, country: str):
    reg = registries.get(country.upper())
    if reg is None:
        raise HTTPException(422, f"No registry connector for '{country}'. Supported countries: {', '.join(sorted(REGISTRIES))}")
    return reg


@router.get("/{country}/search")
def registry_search(country: str, _: CurrentUser, registries: Annotated[dict, Depends(get_registries)],
                    name: str = Query(min_length=2, max_length=300)):
    """Live registry search; nothing is stored. Only registries with a name search support it."""
    reg = pick(registries, country)
    try:
        return [c.__dict__ for c in reg.search(name)]
    except SearchNotSupported as e:
        raise HTTPException(422, str(e)) from None
    except RegistryError as e:
        raise HTTPException(502, str(e)) from None
