"""Google Places API (New) adapter'i. GOOGLE_PLACES_API_KEY yoksa devre disi.

Text Search sayfa basina max 20, toplam max 60 sonuc dondurur; bu yuzden buyuk bolgeler
grid hucrelerine bolunup her hucre ayri taranir (locationRestriction.rectangle).
Kalici saklama sarti: place_id disindaki alanlar saklanmaz (Company.restricted=True);
ad/telefon/adres firmanin kendi sitesinden doldurulur.
"""
from __future__ import annotations

import logging

import requests

import config
from sources.base import Company, LeadSource, normalize_website, parse_location
from sources.osm import OSMSource

log = logging.getLogger(__name__)

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join(
    "places." + f
    for f in (
        "id", "displayName", "websiteUri", "nationalPhoneNumber", "formattedAddress",
        "primaryTypeDisplayName", "rating", "userRatingCount", "location",
    )
) + ",nextPageToken"
MAX_PAGES = 3  # API siniri ~60 sonuc


def grid_cells(bbox: tuple[float, float, float, float], n: int) -> list[tuple[float, float, float, float]]:
    """bbox'u n x n hucreye boler."""
    s, w, north, e = bbox
    dlat, dlon = (north - s) / n, (e - w) / n
    return [
        (s + i * dlat, w + j * dlon, s + (i + 1) * dlat, w + (j + 1) * dlon)
        for i in range(n)
        for j in range(n)
    ]


class GooglePlacesSource(LeadSource):
    name = "google_places"

    def __init__(self, api_key: str | None = None, session: requests.Session | None = None, grid: int = 1):
        super().__init__()
        self.api_key = config.GOOGLE_PLACES_API_KEY if api_key is None else api_key
        self.session = session or requests.Session()
        self.grid = grid

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _post(self, body: dict) -> dict:
        r = self.session.post(
            SEARCH_URL,
            json=body,
            headers={
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": FIELD_MASK,
                "User-Agent": config.USER_AGENT,
            },
            timeout=config.HTTP_TIMEOUT_SECONDS,
        )
        self.cost_usd += config.COST_PLACES_TEXT_SEARCH_REQUEST
        r.raise_for_status()
        return r.json()

    def _search_cell(self, query: str, cell: tuple[float, float, float, float] | None) -> list[dict]:
        body: dict = {"textQuery": query, "pageSize": 20}
        if cell:
            s, w, n, e = cell
            body["locationRestriction"] = {
                "rectangle": {
                    "low": {"latitude": s, "longitude": w},
                    "high": {"latitude": n, "longitude": e},
                }
            }
        places: list[dict] = []
        for _ in range(MAX_PAGES):
            data = self._post(body)
            places += data.get("places", [])
            token = data.get("nextPageToken")
            if not token:
                break
            body["pageToken"] = token
        return places

    def search(self, niche: str, location: str, limit: int) -> list[Company]:
        if not self.is_available():
            raise RuntimeError("GOOGLE_PLACES_API_KEY yok; kaynak devre disi")
        query = f"{niche} in {location}"
        cells: list[tuple[float, float, float, float] | None] = [None]
        if self.grid > 1:
            cells = grid_cells(OSMSource().geocode(location), self.grid)  # bbox icin Nominatim
        city, state = parse_location(location)
        out: list[Company] = []
        seen: set[str] = set()
        for cell in cells:
            for p in self._search_cell(query, cell):
                pid = p.get("id", "")
                site = normalize_website(p.get("websiteUri"))
                if not site or pid in seen:
                    continue
                seen.add(pid)
                out.append(
                    Company(
                        name=(p.get("displayName") or {}).get("text", ""),
                        website=site,
                        phone=p.get("nationalPhoneNumber", ""),
                        address=p.get("formattedAddress", ""),
                        city=city,
                        state=state,
                        category=(p.get("primaryTypeDisplayName") or {}).get("text", niche),
                        rating=p.get("rating"),
                        review_count=p.get("userRatingCount"),
                        source=self.name,
                        source_id=pid,
                        lat=(p.get("location") or {}).get("latitude"),
                        lon=(p.get("location") or {}).get("longitude"),
                        restricted=True,
                    )
                )
                if len(out) >= limit:
                    return out
        return out
