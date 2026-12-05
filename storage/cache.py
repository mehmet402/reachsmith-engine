"""Onbellek: taranan siteler ve kaynak arama sonuclari TTL boyunca tekrar istenmez.

Google Places: kalici olarak yalnizca place_id (+ firmanin kendi website domaini, siteyi taramak icin
zorunlu) saklanir; ad/adres/telefon/puan/yorum sayisi saklanmaz. Bkz. DECISIONS.md.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session, sessionmaker

import config
from crawler.site import SiteData
from sources.base import Company
from storage.models import SearchCache, SiteCache


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fresh(ts: datetime, ttl_days: float) -> bool:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return _now() - ts < timedelta(days=ttl_days)


class Cache:
    def __init__(self, sf: sessionmaker[Session], site_ttl_days: float | None = None,
                 places_ttl_days: float | None = None, enabled: bool = True) -> None:
        self.sf = sf
        self.site_ttl = config.CACHE_TTL_DAYS if site_ttl_days is None else site_ttl_days
        self.places_ttl = config.PLACES_CACHE_TTL_DAYS if places_ttl_days is None else places_ttl_days
        self.enabled = enabled
        self.hits = {"site": 0, "search": 0}

    # --- site ---
    def get_site(self, domain: str) -> SiteData | None:
        if not self.enabled:
            return None
        with self.sf() as s:
            row = s.get(SiteCache, domain)
            if row and _fresh(row.fetched_at, self.site_ttl if json.loads(row.payload).get("ok") else 3):
                self.hits["site"] += 1
                return SiteData.from_dict(json.loads(row.payload))
        return None

    def put_site(self, domain: str, site: SiteData) -> None:
        with self.sf() as s:
            row = s.get(SiteCache, domain) or SiteCache(domain=domain, payload="")
            row.fetched_at, row.payload = _now(), json.dumps(site.to_dict())
            s.merge(row)
            s.commit()

    # --- genel JSON (ornegin eyalet sicili sorgulari) ---
    def get_json(self, key: str, ttl_days: float | None = None):
        if not self.enabled:
            return None
        with self.sf() as s:
            row = s.get(SearchCache, key)
            if row and _fresh(row.fetched_at, ttl_days or self.site_ttl):
                self.hits["search"] += 1
                return json.loads(row.payload)
        return None

    def put_json(self, key: str, source: str, value) -> None:
        with self.sf() as s:
            s.merge(SearchCache(key=key, source=source, fetched_at=_now(), payload=json.dumps(value)))
            s.commit()

    # --- arama ---
    @staticmethod
    def search_key(source: str, niche: str, location: str, limit: int, hints: dict | None, grid: int = 1) -> str:
        raw = json.dumps([source, niche.lower(), location.lower(), limit, hints or {}, grid], sort_keys=True)
        return hashlib.sha1(raw.encode()).hexdigest()

    def get_search(self, key: str, source: str) -> list[Company] | None:
        if not self.enabled:
            return None
        ttl = self.places_ttl if source == "google_places" else self.site_ttl
        with self.sf() as s:
            row = s.get(SearchCache, key)
            if row and _fresh(row.fetched_at, ttl):
                self.hits["search"] += 1
                return [Company(**d) for d in json.loads(row.payload)]
        return None

    def put_search(self, key: str, source: str, companies: list[Company]) -> None:
        if source == "google_places":  # sadece place_id + website + sorgu konumu
            payload = [{"name": "", "website": c.website, "source": c.source, "source_id": c.source_id,
                        "city": c.city, "state": c.state, "restricted": True} for c in companies]
        else:
            payload = [c.__dict__ for c in companies]
        with self.sf() as s:
            s.merge(SearchCache(key=key, source=source, fetched_at=_now(), payload=json.dumps(payload)))
            s.commit()
