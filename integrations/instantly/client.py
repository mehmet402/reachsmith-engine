"""Instantly API v2 istemcisi -- YALNIZCA veri aktarimi icin.

Bu modul e-posta GONDERMEZ ve kampanya BASLATMAZ/AKTIFLESTIRMEZ: activate/pause/launch uclari hic cagrilmaz.
Kullanilan uclar: POST /api/v2/lead-lists, POST /api/v2/leads/add, POST /api/v2/leads/list (okuma),
GET /api/v2/campaigns/{id} (yalnizca durum okuma). Kimlik: Authorization: Bearer <INSTANTLY_API_KEY>.
Sema, resmi belgeden (developer.instantly.ai) dogrulandi; GERCEK API'ye henuz istek atilmadi (yalniz mock testler).
"""
from __future__ import annotations

import time

import requests

import config

BASE = "https://api.instantly.ai"
CAMPAIGN_STATUS = {0: "draft", 1: "active", 2: "paused", 3: "completed", 4: "running_subsequences",
                   -99: "account_suspended", -1: "accounts_unhealthy", -2: "bounce_protect"}
SAFE_CAMPAIGN_STATUSES = {0, 2}   # yalnizca draft / paused


class InstantlyError(RuntimeError):
    pass


class InstantlyClient:
    def __init__(self, api_key: str | None = None, session: requests.Session | None = None) -> None:
        self.api_key = config.INSTANTLY_API_KEY if api_key is None else api_key
        self.session = session or requests.Session()

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _req(self, method: str, path: str, **kw) -> dict:
        if not self.is_available():
            raise InstantlyError("INSTANTLY_API_KEY yok; modul kapali")
        for attempt in range(2):
            r = self.session.request(method, BASE + path, headers={"Authorization": f"Bearer {self.api_key}"},
                                     timeout=30, **kw)
            if r.status_code == 429 and attempt == 0:
                time.sleep(min(int(r.headers.get("Retry-After", "5") or 5), 60))
                continue
            if r.status_code >= 400:
                raise InstantlyError(f"Instantly {method} {path} -> HTTP {r.status_code}: {r.text[:200]}")
            return r.json()
        raise InstantlyError("Instantly: istek siniri (429)")

    def create_lead_list(self, name: str) -> str:
        return self._req("POST", "/api/v2/lead-lists", json={"name": name})["id"]

    def campaign_status(self, campaign_id: str) -> int:
        return int(self._req("GET", f"/api/v2/campaigns/{campaign_id}")["status"])

    def existing_emails(self, emails: list[str]) -> set[str]:
        """Calisma alaninda zaten olan e-postalar (okuma). contacts alani sayfa basina en fazla 100."""
        found: set[str] = set()
        for i in range(0, len(emails), 100):
            chunk = emails[i:i + 100]
            data = self._req("POST", "/api/v2/leads/list", json={"contacts": chunk, "limit": 100})
            found |= {(x.get("email") or "").lower() for x in data.get("items", [])}
        return found

    def add_leads(self, leads: list[dict], list_id: str | None = None, campaign_id: str | None = None,
                  idempotency_key: str | None = None) -> dict:
        if bool(list_id) == bool(campaign_id):
            raise InstantlyError("list_id veya campaign_id'den tam biri verilmeli")
        if not 1 <= len(leads) <= 1000:
            raise InstantlyError("tek istekte 1-1000 lead")
        body: dict = {"leads": leads, "skip_if_in_workspace": True, "verify_leads_on_import": False}
        body["list_id" if list_id else "campaign_id"] = list_id or campaign_id
        if idempotency_key:
            body["idempotency_key"] = idempotency_key[:128]
        return self._req("POST", "/api/v2/leads/add", json=body)
