"""Lead kaynaklari icin ortak arayuz. Yeni kaynak = yeni adapter."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from urllib.parse import urlparse


def domain_of(url: str | None) -> str:
    """'https://www.Foo.com/a' -> 'foo.com'."""
    if not url:
        return ""
    url = url.strip()
    if "//" not in url:
        url = "http://" + url
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def normalize_website(url: str | None) -> str:
    if not url:
        return ""
    url = url.strip().split(";")[0].strip()
    if not url:
        return ""
    if "//" not in url:
        url = "http://" + url
    return url


@dataclass
class Company:
    name: str
    website: str = ""
    phone: str = ""
    address: str = ""
    city: str = ""
    state: str = ""
    category: str = ""
    rating: float | None = None
    review_count: int | None = None
    source: str = ""
    source_id: str = ""  # OSM id veya Places place_id
    lat: float | None = None
    lon: float | None = None
    # True ise (Google Places) place_id disindaki alanlar kalici saklanmaz;
    # ad/telefon/adres firmanin kendi sitesinden doldurulur.
    restricted: bool = False
    brand: str = ""  # OSM brand etiketi (zincir tespiti icin)

    @property
    def domain(self) -> str:
        return domain_of(self.website)


class LeadSource(ABC):
    name: str = ""

    def __init__(self) -> None:
        self.cost_usd: float = 0.0  # bu kaynagin toplam harcamasi
        self.budget = None  # storage.usage.Budget; None = sinirsiz
        self.warnings: list[str] = []

    @abstractmethod
    def is_available(self) -> bool:
        """Anahtar vb. yoksa False -> kaynak devre disi."""

    @abstractmethod
    def search(self, niche: str, location: str, limit: int, hints: dict | None = None) -> list[Company]:
        """Web sitesi olan firmalari dondur (en fazla `limit`).
        hints (profil): keywords, osm_tags, exclude_regex."""


def parse_location(location: str) -> tuple[str, str]:
    """'Phoenix, AZ' -> ('Phoenix', 'AZ')."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return (parts[0] if parts else ""), ""
