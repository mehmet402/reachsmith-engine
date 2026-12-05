"""Colorado: Secretary of State 'Business Entities in Colorado' acik verisi (Socrata, anahtarsiz, ucretsiz).

Veri seti: https://data.colorado.gov/resource/4ykn-tg5h.json  (alanlar: entityname, entityformdate,
entitystatus, entitytype, principalcity ...). Anonim istek sinirlidir: istekler arasi bekleme + onbellek.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

import requests

import config
from signals.registry.base import RegistryRecord, RegistrySource, norm_entity

log = logging.getLogger(__name__)
URL = "https://data.colorado.gov/resource/4ykn-tg5h.json"


class ColoradoRegistry(RegistrySource):
    state = "CO"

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
                "$where": f"upper(entityname) like '%{pat}%' AND entitystatus='Good Standing'",
                "$select": "entityname,entityformdate,entitystatus,entitytype,principalcity",
                "$order": "entityformdate DESC", "$limit": 20}, timeout=config.HTTP_TIMEOUT_SECONDS * 2)
            r.raise_for_status()
            rows = r.json()
        except (requests.RequestException, ValueError) as exc:
            log.warning("Colorado sicil sorgusu basarisiz: %s", exc)
            return None
        for row in rows:  # tam isim eslesmesi; sehir verilmisse onu tercih et
            if norm_entity(row.get("entityname", "")) != key:
                continue
            if city and row.get("principalcity", "").lower() not in ("", city.lower()):
                continue
            return RegistryRecord(row["entityname"], datetime.fromisoformat(row["entityformdate"]).date(),
                                  row.get("entitystatus", ""), row.get("entitytype", ""), row.get("principalcity", ""))
        return None
