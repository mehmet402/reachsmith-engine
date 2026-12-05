from sources.base import Company, LeadSource
from sources.google_places import GooglePlacesSource
from sources.osm import OSMSource

REGISTRY: dict[str, type[LeadSource]] = {
    OSMSource.name: OSMSource,
    GooglePlacesSource.name: GooglePlacesSource,
}


def get_source(name: str) -> LeadSource:
    if name not in REGISTRY:
        raise ValueError(f"Bilinmeyen kaynak: {name}. Secenekler: {', '.join(REGISTRY)}")
    src = REGISTRY[name]()
    if not src.is_available():
        raise RuntimeError(f"Kaynak '{name}' devre disi (API anahtari .env icinde yok).")
    return src


__all__ = ["Company", "LeadSource", "REGISTRY", "get_source"]
