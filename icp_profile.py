"""ICP profilleri: profiles/<ad>.yaml  ->  python run.py --profile <ad>"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

import os

BUILTIN_PROFILES_DIR = Path(__file__).resolve().parent / "profiles"
# Sunucuda kalici klasor (or. /data/profiles); yoksa repodaki profiles/
PROFILES_DIR = Path(os.getenv("PROFILES_DIR", "").strip() or BUILTIN_PROFILES_DIR)


class ProfileError(ValueError):
    pass


@dataclass
class Profile:
    name: str
    niche: str
    locations: list[str]
    source: str = "osm"
    limit: int = 20                       # her konum icin
    keywords: list[str] = field(default_factory=list)
    target_titles: list[str] = field(default_factory=list)
    verifier: str | None = None
    weights: dict[str, float] = field(default_factory=dict)  # skor agirliklarini profile gore ez
    osm_tags: list[str] = field(default_factory=list)
    exclude_regex: str = ""
    # filtreler
    exclude_chains: bool = True
    min_rating: float | None = None       # puan bilgisi olmayan firmalar elenmez
    min_reviews: int | None = None
    require_decision_maker: bool = False
    min_score: float = 0

    @property
    def hints(self) -> dict:
        return {"keywords": self.keywords, "osm_tags": self.osm_tags, "exclude_regex": self.exclude_regex}


def load_profile(name_or_path: str, directory: Path = PROFILES_DIR) -> Profile:
    p = Path(name_or_path)
    if not p.suffix:
        p = directory / f"{name_or_path}.yaml"
    if not p.exists():
        raise ProfileError(f"Profil bulunamadi: {p}")
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ProfileError(f"{p}: gecersiz YAML")
    filters = data.pop("filters", {}) or {}
    locs = data.pop("locations", None) or ([data.pop("location")] if data.get("location") else [])
    if not data.get("niche"):
        raise ProfileError(f"{p}: 'niche' zorunlu")
    if not locs:
        raise ProfileError(f"{p}: 'locations' zorunlu")
    known = set(Profile.__dataclass_fields__)
    merged = {**{k: v for k, v in data.items() if k in known}, **{k: v for k, v in filters.items() if k in known}}
    unknown = (set(data) | set(filters)) - known - {"description"}
    if unknown:
        raise ProfileError(f"{p}: bilinmeyen alan(lar): {', '.join(sorted(unknown))}")
    merged.setdefault("name", p.stem)
    merged["locations"] = [str(x) for x in locs]
    return Profile(**merged)


def list_profiles(directory: Path = PROFILES_DIR) -> list[str]:
    return sorted(p.stem for p in directory.glob("*.yaml")) if directory.exists() else []
