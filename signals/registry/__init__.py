"""Eyalet sicilleri. Calisan: Colorado, Texas. AZ/UT iskelet (acik veri yok; bkz. stubs.py)."""
from signals.registry.base import RegistryRecord, RegistrySource
from signals.registry.colorado import ColoradoRegistry
from signals.registry.stubs import ArizonaRegistry, UtahRegistry
from signals.registry.texas import TexasRegistry

REGISTRIES: dict[str, type[RegistrySource]] = {
    "CO": ColoradoRegistry, "AZ": ArizonaRegistry, "UT": UtahRegistry, "TX": TexasRegistry,
}


def get_registry(state: str) -> RegistrySource | None:
    cls = REGISTRIES.get(state.upper())
    if not cls:
        return None
    reg = cls()
    return reg if reg.is_available() else None


__all__ = ["RegistryRecord", "RegistrySource", "REGISTRIES", "get_registry"]
