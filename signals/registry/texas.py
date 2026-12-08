"""Texas: Comptroller 'Active Franchise Taxpayers' acik verisi (data.texas.gov, Socrata, anahtarsiz, ucretsiz).

Veri seti: https://data.texas.gov/resource/9cir-efmm.json (2026-12 itibariyla dogrulandi). Alanlar:
taxpayer_name, taxpayer_city, sos_charter_date (SOS kurulus tarihi; bazi kayitlarda bos),
responsibility_beginning_date (vergi sorumlulugu baslangici; yedek tarih), sos_status_code (A = aktif).
Not: Yalniz franchise vergisine tabi aktif tuzel kisileri icerir (sahis isletmeleri yok).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

import requests

import config
from signals.registry.base import RegistryRecord, RegistrySource, norm_entity

log = logging.getLogger(__name__)
URL = "https://data.texas.gov/resource/9cir-efmm.json"


def _date(v: str | None):
    return datetime.fromisoformat(v[:19]).date() if v else None


class TexasRegistry(RegistrySource):
    state = "TX"

    def __init__(self, session: requests.Session | None = None, gap: float = 1.0) -> None:
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT
        self.gap, self._last = gap, 0.0

    def is_available(self) -> bool:
        return True

    def lookup(self, company_name: str, city: str = "") -> RegistryRecord | None:
        key = norm_entity(company_name)
        if len(key) < 4:
            return None
        pat = key.upper().replace("'", "''").replace("%", "")
        wait = self.gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        try:
            r = self.session.get(URL, params={
                "$where": f"upper(taxpayer_name) like '%{pat}%'",
                "$select": "taxpayer_name,taxpayer_city,sos_charter_date,responsibility_beginning_date,"
                           "sos_status_code,taxpayer_organizational_type",
                "$limit": 25}, timeout=config.HTTP_TIMEOUT_SECONDS * 2)
            r.raise_for_status()
            rows = r.json()
        except (requests.RequestException, ValueError) as exc:
            log.warning("Texas sicil sorgusu basarisiz: %s", exc)
            return None
        best = None
        for row in rows:  # tam isim eslesmesi; sehir verilmisse onu tercih et
            if norm_entity(row.get("taxpayer_name", "")) != key:
                continue
            if row.get("sos_status_code", "A") not in ("A", ""):
                continue
            formed = _date(row.get("sos_charter_date")) or _date(row.get("responsibility_beginning_date"))
            if not formed:
                continue
            rec = RegistryRecord(row["taxpayer_name"], formed, "Active", row.get("taxpayer_organizational_type", ""),
                                 row.get("taxpayer_city", "").title())
            if city and rec.city.lower() == city.lower():
                return rec
            best = best or rec
        return best
