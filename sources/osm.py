"""OpenStreetMap kaynagi: Nominatim (konum -> bbox) + Overpass (firma arama).

Ucretsiz, anahtarsiz. Kullanim kurallari: anlamli User-Agent, istekler arasi bekleme,
kucuk sorgular (limit'li `out`, sunucu timeout'u).
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import requests

import config
from sources.base import Company, LeadSource, domain_of, normalize_website, parse_location

log = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
REQUEST_GAP_SECONDS = 2.0  # Nominatim politikasi: en fazla 1 istek/sn; biz daha yavas gideriz
_NICHES_FILE = Path(__file__).with_name("osm_niches.json")


def load_niche_map() -> dict:
    data = json.loads(_NICHES_FILE.read_text(encoding="utf-8"))
    return {k.lower(): v for k, v in data.items() if not k.startswith("_")}


def niche_rule(niche: str, hints: dict | None = None) -> dict:
    """Nis kurali; hints (profil): keywords -> ek ad kelimeleri, osm_tags -> ek etiketler, exclude_regex."""
    rule = dict(_base_rule(niche))
    hints = hints or {}
    rule["tags"] = list(rule.get("tags", [])) + list(hints.get("osm_tags", []))
    kws = [k.strip() for k in hints.get("keywords", []) if k.strip()]
    if kws:
        rule["extra_regex"] = "(^|[^A-Za-z])(" + "|".join(re.escape(k) for k in kws) + ")"
    if hints.get("exclude_regex"):
        rule["exclude_regex"] = "|".join(x for x in (rule.get("exclude_regex"), hints["exclude_regex"]) if x)
    return rule


def _base_rule(niche: str) -> dict:
    """Niş icin etiket + ad regex'i. Eslesme yoksa niş kelimelerinden uretir."""
    niche_l = niche.strip().lower()
    rules = load_niche_map()
    if niche_l in rules:
        return rules[niche_l]
    words = [w for w in re.split(r"[^a-z0-9]+", niche_l) if len(w) > 2]
    return {"tags": [], "name_regex": "(^|[^A-Za-z])(" + "|".join(re.escape(w) for w in words) + ")"}


def build_overpass_query(bbox: tuple[float, float, float, float], rule: dict, limit: int) -> str:
    s, w, n, e = bbox
    box = f"({s},{w},{n},{e})"
    has_site = '[~"^(contact:)?website$"~"."]'
    parts = []
    for tag in rule.get("tags", []):
        k, v = tag.split("=", 1)
        parts.append(f'nwr["{k}"="{v}"]{has_site}{box};')
    for rx in (rule.get("name_regex"), rule.get("extra_regex")):
        if rx:
            parts.append(f'nwr["name"~"{rx}",i]{has_site}{box};')
    body = "".join(parts)
    return f"[out:json][timeout:60];({body});out center tags {limit};"


class OSMSource(LeadSource):
    name = "osm"

    def __init__(self, session: requests.Session | None = None, gap: float = REQUEST_GAP_SECONDS, backoff: float = 15.0):
        super().__init__()
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT
        self.gap = gap
        self.backoff = backoff
        self._last = 0.0

    def is_available(self) -> bool:
        return True

    def _wait(self) -> None:
        delta = time.monotonic() - self._last
        if delta < self.gap:
            time.sleep(self.gap - delta)
        self._last = time.monotonic()

    def geocode(self, location: str) -> tuple[float, float, float, float]:
        """Konum -> (south, west, north, east)."""
        self._wait()
        r = self.session.get(
            NOMINATIM_URL,
            params={"q": f"{location}, USA", "format": "jsonv2", "limit": 1},
            timeout=config.HTTP_TIMEOUT_SECONDS,
        )
        r.raise_for_status()
        data = r.json()
        if not data:
            raise ValueError(f"Konum bulunamadi: {location}")
        s, n, w, e = (float(x) for x in data[0]["boundingbox"])
        return s, w, n, e

    def _overpass(self, query: str, rounds: int = 3) -> list[dict]:
        """Sunuculari sirayla dener; mesgulse (429/5xx/JSON degil) ustel geri cekilmeyle tekrarlar."""
        last_err: Exception | None = None
        for attempt in range(rounds):
            for url in OVERPASS_URLS:
                self._wait()
                try:
                    r = self.session.post(url, data={"data": query}, timeout=90)
                    if r.status_code == 429 or r.status_code >= 500:
                        last_err = RuntimeError(f"{url} -> HTTP {r.status_code}")
                        continue
                    r.raise_for_status()
                    return r.json().get("elements", [])
                except (requests.RequestException, ValueError) as exc:
                    last_err = exc
                    log.warning("Overpass hatasi (%s): %s", url, exc)
            if attempt < rounds - 1:
                time.sleep(self.backoff * 2**attempt)
        raise RuntimeError(f"Overpass sorgusu basarisiz (sunucular mesgul olabilir, biraz sonra tekrar dene): {last_err}")

    def search(self, niche: str, location: str, limit: int, hints: dict | None = None) -> list[Company]:
        bbox = self.geocode(location)
        rule = niche_rule(niche, hints)
        if not rule.get("tags") and not rule.get("name_regex"):
            raise ValueError(f"Nis icin arama kriteri uretilemedi: {niche!r}")
        elements = self._overpass(build_overpass_query(bbox, rule, limit * 3))
        return self.parse_elements(elements, location, niche, limit, rule)

    @staticmethod
    def parse_elements(
        elements: list[dict], location: str, niche: str, limit: int, rule: dict | None = None
    ) -> list[Company]:
        loc_city, loc_state = parse_location(location)
        rule = rule or {}
        exclude = re.compile(rule["exclude_regex"], re.I) if rule.get("exclude_regex") else None
        want = [tuple(t.split("=", 1)) for t in rule.get("tags", [])]

        def tag_hit(el: dict) -> bool:  # etiketle eslesenler (guvenilir) one alinir
            t = el.get("tags", {})
            return any(t.get(k) == v for k, v in want)

        elements = sorted(elements, key=lambda el: not tag_hit(el))
        out: list[Company] = []
        seen: set[str] = set()
        for el in elements:
            t = el.get("tags", {})
            site = normalize_website(t.get("website") or t.get("contact:website"))
            dom = domain_of(site)
            name = t.get("name")
            if not (name and dom) or dom in seen or (exclude and exclude.search(name)):
                continue
            seen.add(dom)
            street = " ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x)
            city = t.get("addr:city", loc_city)
            state = t.get("addr:state", loc_state)
            addr = ", ".join(x for x in (street, city, state, t.get("addr:postcode")) if x)
            center = el.get("center", {})
            out.append(
                Company(
                    name=name,
                    website=site,
                    phone=t.get("phone") or t.get("contact:phone") or "",
                    address=addr,
                    city=city,
                    state=state,
                    category=t.get("office") or t.get("craft") or t.get("shop") or t.get("amenity") or niche,
                    source="osm",
                    source_id=f"{el.get('type', 'node')}/{el.get('id')}",
                    brand=t.get("brand") or t.get("brand:wikidata") or "",
                    lat=el.get("lat", center.get("lat")),
                    lon=el.get("lon", center.get("lon")),
                )
            )
            if len(out) >= limit:
                break
        return out
