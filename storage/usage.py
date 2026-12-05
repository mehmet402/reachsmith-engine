"""Kota / maliyet korumasi: calisma basina limit + gunluk/aylik sayac (SQLite) + ucretsiz kota.

Her harici istek/kredi `Budget.consume()` ile harcanir. Limit asilacaksa False doner ve
cagiran taraf durur (Places: kismi sonuc; dogrulama: "unverified").
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import config
from storage.models import UsageEvent

log = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Budget:
    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        run_limits: dict[str, int] | None = None,       # kind -> max (places | verify)
        monthly_limits: dict[str, int] | None = None,   # service -> max (sert ust sinir)
        daily_limits: dict[str, int] | None = None,
        free_quota: dict[str, int] | None = None,       # service -> aylik ucretsiz birim
        unit_price: dict[str, float] | None = None,     # service -> USD/birim (kota asildiktan sonra)
        warn_ratio: float | None = None,
        run_id: int | None = None,
        now=_utcnow,
    ) -> None:
        self.sf = session_factory
        self.run_limits = {"places": config.MAX_PLACES_REQUESTS_PER_RUN,
                           "verify": config.MAX_VERIFICATIONS_PER_RUN, **(run_limits or {})}
        self.monthly_limits = {**config.MONTHLY_LIMITS, **(monthly_limits or {})}
        self.daily_limits = {**config.DAILY_LIMITS, **(daily_limits or {})}
        self.free_quota = {**config.FREE_MONTHLY_QUOTA, **(free_quota or {})}
        self.unit_price = {**config.UNIT_PRICE, **(unit_price or {})}
        self.warn_ratio = config.QUOTA_WARN_RATIO if warn_ratio is None else warn_ratio
        self.run_id = run_id
        self.now = now
        self.run_used: Counter = Counter()      # kind -> adet
        self.service_used: Counter = Counter()  # service -> adet (bu calisma)
        self.run_usd: Counter = Counter()       # service -> USD (bu calisma)
        self.warnings: list[str] = []
        self.denied: Counter = Counter()        # kind -> reddedilen sayisi
        self._mem: list[tuple[str, int, datetime]] = []  # DB yoksa

    # --- sayaclar -----------------------------------------------------
    def _sum(self, service: str, since: datetime) -> int:
        if self.sf is None:
            return sum(u for s, u, t in self._mem if s == service and t >= since)
        with self.sf() as s:
            return int(s.scalar(select(func.coalesce(func.sum(UsageEvent.units), 0)).where(
                UsageEvent.service == service, UsageEvent.ts >= since)) or 0)

    def month_used(self, service: str) -> int:
        n = self.now()
        return self._sum(service, n.replace(day=1, hour=0, minute=0, second=0, microsecond=0))

    def day_used(self, service: str) -> int:
        n = self.now()
        return self._sum(service, n.replace(hour=0, minute=0, second=0, microsecond=0))

    def _record(self, service: str, kind: str, n: int) -> None:
        if self.sf is None:
            self._mem.append((service, n, self.now()))
            return
        with self.sf() as s:
            s.add(UsageEvent(service=service, kind=kind, units=n, run_id=self.run_id, ts=self.now()))
            s.commit()

    def remaining(self, service: str, kind: str) -> int:
        """Bu calismada bu servisten en fazla kac birim daha harcanabilir."""
        caps = [self.run_limits.get(kind, 10**9) - self.run_used[kind]]
        if service in self.monthly_limits:
            caps.append(self.monthly_limits[service] - self.month_used(service))
        if service in self.daily_limits:
            caps.append(self.daily_limits[service] - self.day_used(service))
        return max(0, min(caps))

    # --- harcama --------------------------------------------------------
    def consume(self, service: str, kind: str, n: int = 1) -> bool:
        if self.remaining(service, kind) < n:
            self.denied[kind] += n
            msg = f"{service}: limit doldu (calisma/gunluk/aylik) -> durduruldu"
            if msg not in self.warnings:
                self.warnings.append(msg)
            return False
        before = self.month_used(service)
        self._record(service, kind, n)
        self.run_used[kind] += n
        self.service_used[service] += n
        free = self.free_quota.get(service, 0)
        billable = max(0, before + n - free) - max(0, before - free)
        self.run_usd[service] += billable * self.unit_price.get(service, 0.0)
        limit = self.monthly_limits.get(service) or free
        if limit and (before + n) / limit >= self.warn_ratio and (before / limit) < self.warn_ratio:
            self.warnings.append(f"{service}: aylik kotanin %{int(self.warn_ratio * 100)}'ine ulasildi ({before + n}/{limit})")
        return True

    def refund(self, service: str, kind: str, n: int = 1) -> None:
        """Saglayici krediyi iade ediyorsa (ornegin 'unknown' sonuc) sayaci geri al."""
        self._record(service, kind, -n)
        self.run_used[kind] -= n
        self.service_used[service] -= n

    def summary_lines(self) -> list[str]:
        out = []
        for svc, used in self.service_used.items():
            parts = [f"bu calisma {used}"]
            if svc in self.monthly_limits:
                parts.append(f"ay {self.month_used(svc)}/{self.monthly_limits[svc]}")
            elif svc in self.free_quota:
                parts.append(f"ay {self.month_used(svc)} (ucretsiz kota {self.free_quota[svc]})")
            if svc in self.daily_limits:
                parts.append(f"gun {self.day_used(svc)}/{self.daily_limits[svc]}")
            out.append(f"{svc}: " + ", ".join(parts) + f" | maliyet ${self.run_usd[svc]:.4f}")
        return out
