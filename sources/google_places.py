"""Google Places API (New) adapter'i. GOOGLE_PLACES_API_KEY yoksa devre disi.

Text Search sayfa basina max 20, toplam max 60 sonuc dondurur; buyuk bolgeler grid hucrelerine
bolunup her hucre ayri taranir (locationRestriction.rectangle). Her HTTP istegi (sayfa dahil)
Budget uzerinden sayilir: calisma basina MAX_PLACES_REQUESTS_PER_RUN, aylik ucretsiz kota.

SKU notu: field mask'e gore faturalanir. Burada istenen alanlar (ad, adres, website, telefon, puan,
yorum sayisi, kategori) Text Search *Enterprise* SKU'sunu tetikler (website/telefon/puan/yorum
sayisi Enterprise alanlaridir; ad/adres/konum/kategori Pro). Enterprise: ayda 1000 ucretsiz istek,
sonrasi ~35 USD / 1000 istek (README'ye bak; guncel fiyati Google'dan dogrula).

Kalici saklama: place_id disindaki alanlar DB'ye yazilmaz (Company.restricted=True).
"""
from __future__ import annotations

import logging
import math

import requests

import config
from sources.base import Company, LeadSource, normalize_website, parse_location
from sources.osm import OSMSource

log = logging.getLogger(__name__)

SERVICE = "google_places"
SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
# Yalnizca gerekli alanlar (gereksiz alan = daha pahali SKU).
FIELDS = (
    "id", "displayName", "formattedAddress", "websiteUri", "nationalPhoneNumber",
    "rating", "userRatingCount", "primaryTypeDisplayName", "location",
)
FIELD_MASK = ",".join("places." + f for f in FIELDS) + ",nextPageToken"
PAGE_SIZE = 20
MAX_PAGES = 3  # API siniri ~60 sonuc


class BudgetExceeded(Exception):
    pass


def grid_cells(bbox: tuple[float, float, float, float], n: int) -> list[tuple[float, float, float, float]]:
    """bbox'u n x n hucreye boler."""
    s, w, north, e = bbox
    dlat, dlon = (north - s) / n, (e - w) / n
    return [
        (s + i * dlat, w + j * dlon, s + (i + 1) * dlat, w + (j + 1) * dlon)
        for i in range(n)
        for j in range(n)
    ]


def estimate_requests(limit: int, grid: int = 1) -> int:
    """Tahmini istek sayisi: limit'in iki kati aday / sayfa boyutu (sayfa basina 1 istek), en az hucre sayisi."""
    cells = max(1, grid * grid)
    return max(cells, math.ceil(limit * 2 / PAGE_SIZE))


class GooglePlacesSource(LeadSource):
    name = SERVICE

    def __init__(self, api_key: str | None = None, session: requests.Session | None = None, grid: int = 1):
        super().__init__()
        self.api_key = config.GOOGLE_PLACES_API_KEY if api_key is None else api_key
        self.session = session or requests.Session()
        self.grid = grid
        self.requests_made = 0
        self.stopped = False  # istek limiti doldu

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _post(self, body: dict) -> dict:
        if self.budget is not None:
            if not self.budget.consume(SERVICE, "places"):
                raise BudgetExceeded("Places istek limiti doldu")
        else:
            self.cost_usd += config.COST_PLACES_TEXT_SEARCH_REQUEST
        self.requests_made += 1
        r = self.session.post(
            SEARCH_URL,
            json=body,
            headers={"X-Goog-Api-Key": self.api_key, "X-Goog-FieldMask": FIELD_MASK, "User-Agent": config.USER_AGENT},
            timeout=config.HTTP_TIMEOUT_SECONDS,
        )
        r.raise_for_status()
        return r.json()

    def _search_cell(self, query: str, cell: tuple[float, float, float, float] | None) -> list[dict]:
        body: dict = {"textQuery": query, "pageSize": PAGE_SIZE}
        if cell:
            s, w, n, e = cell
            body["locationRestriction"] = {
                "rectangle": {"low": {"latitude": s, "longitude": w}, "high": {"latitude": n, "longitude": e}}
            }
        places: list[dict] = []
        for _ in range(MAX_PAGES):
            try:
                data = self._post(body)
            except BudgetExceeded:
                self.stopped = True
                break
            places += data.get("places", [])
            token = data.get("nextPageToken")
            if not token:
                break
            body["pageToken"] = token
        return places

    def search(self, niche: str, location: str, limit: int, hints: dict | None = None) -> list[Company]:
        if not self.is_available():
            raise RuntimeError("GOOGLE_PLACES_API_KEY yok; kaynak devre disi")
        kws = (hints or {}).get("keywords") or []
        query = f"{niche} in {location}"
        cells: list[tuple[float, float, float, float] | None] = [None]
        if self.grid > 1:
            cells = grid_cells(OSMSource().geocode(location), self.grid)  # bbox icin Nominatim (ucretsiz)
        city, state = parse_location(location)
        out: list[Company] = []
        seen: set[str] = set()
        try:
            for cell in cells:
                if self.stopped:
                    raise BudgetExceeded()
                for p in self._search_cell(query, cell):
                    pid = p.get("id", "")
                    site = normalize_website(p.get("websiteUri"))
                    if not site or pid in seen:
                        continue
                    seen.add(pid)
                    out.append(Company(
                        name=(p.get("displayName") or {}).get("text", ""), website=site,
                        phone=p.get("nationalPhoneNumber", ""), address=p.get("formattedAddress", ""),
                        city=city, state=state,
                        category=(p.get("primaryTypeDisplayName") or {}).get("text", niche),
                        rating=p.get("rating"), review_count=p.get("userRatingCount"),
                        source=self.name, source_id=pid,
                        lat=(p.get("location") or {}).get("latitude"),
                        lon=(p.get("location") or {}).get("longitude"), restricted=True))
                    if len(out) >= limit:
                        return out
            if self.stopped:
                raise BudgetExceeded()
        except BudgetExceeded:
            self.warnings.append(f"Places istek limiti doldu; {len(out)} firma ile devam ediliyor")
            log.warning(self.warnings[-1])
        return out
