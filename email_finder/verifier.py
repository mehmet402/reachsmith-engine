"""E-posta dogrulama adapter'lari.

Durumlar: valid | catch_all | mx_ok | unverified | risky | invalid | unknown
  - valid/catch_all/invalid/risky: ucretli servis karari
  - unverified: dogrulama yapilmadi (VERIFIER=none veya kredi/limit doldu)
  - mx_ok: ucretsiz kontrol gecti (sozdizimi + MX). Posta kutusunun VAR oldugunu kanitlamaz.
SMTP dogrulamasi bilerek YAPILMAZ (kendi makinemizden SMTP kurali).
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

import dns.exception
import dns.resolver
import requests

import config

log = logging.getLogger(__name__)
SYNTAX_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@([A-Za-z0-9\-]+\.)+[A-Za-z]{2,24}$")


@dataclass
class VerifyResult:
    status: str
    detail: str = ""


class EmailVerifier(ABC):
    name = ""
    cost_per_check = 0.0

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def verify(self, email: str) -> VerifyResult: ...

    def checks_mailbox(self) -> bool:
        """True ise sonuc posta kutusu duzeyinde (ucretli servis)."""
        return False


class FreeVerifier(EmailVerifier):
    name = "free"

    def __init__(self, resolver: dns.resolver.Resolver | None = None) -> None:
        self.resolver = resolver or dns.resolver.Resolver()
        self.resolver.lifetime = 4.0
        self._cache: dict[str, VerifyResult] = {}

    def is_available(self) -> bool:
        return True

    def domain_status(self, domain: str) -> VerifyResult:
        if domain in self._cache:
            return self._cache[domain]
        try:
            answers = self.resolver.resolve(domain, "MX")
            hosts = [str(a.exchange).rstrip(".") for a in answers]
            res = VerifyResult("invalid", "null MX") if not any(hosts) else VerifyResult("mx_ok", f"MX: {hosts[0]}")
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            res = VerifyResult("invalid", "MX kaydi yok")
        except (dns.exception.Timeout, dns.exception.DNSException) as exc:
            res = VerifyResult("unknown", f"DNS hatasi: {exc.__class__.__name__}")
        self._cache[domain] = res
        return res

    def verify(self, email: str) -> VerifyResult:
        if not SYNTAX_RE.match(email):
            return VerifyResult("invalid", "sozdizimi")
        return self.domain_status(email.split("@", 1)[1].lower())


class NoVerifier(EmailVerifier):
    """VERIFIER=none: hicbir kontrol yapma, her adres 'unverified'."""
    name = "none"

    def is_available(self) -> bool:
        return True

    def verify(self, email: str) -> VerifyResult:
        if not SYNTAX_RE.match(email):
            return VerifyResult("invalid", "sozdizimi")
        return VerifyResult("unverified", "dogrulama kapali")


class _HttpVerifier(EmailVerifier):
    key_attr = ""
    exhausted = False  # kredi bitti / kota doldu -> sonraki cagrilar yapilmaz

    def __init__(self, api_key: str | None = None, session: requests.Session | None = None) -> None:
        self.api_key = getattr(config, self.key_attr) if api_key is None else api_key
        self.session = session or requests.Session()
        self.cost_per_check = config.COST_VERIFY[self.name]

    def is_available(self) -> bool:
        return bool(self.api_key)

    def checks_mailbox(self) -> bool:
        return True

    def _get(self, url: str, params: dict) -> dict:
        r = self.session.get(url, params=params, timeout=30)
        if r.status_code in (402, 429):
            self.exhausted = True
            raise CreditsExhausted(f"{self.name}: HTTP {r.status_code}")
        r.raise_for_status()
        return r.json()


class CreditsExhausted(Exception):
    pass


class MillionVerifier(_HttpVerifier):
    name, key_attr = "millionverifier", "MILLIONVERIFIER_API_KEY"
    MAP = {"ok": "valid", "catch_all": "catch_all", "invalid": "invalid", "disposable": "invalid",
           "unknown": "unknown", "error": "unknown"}

    def verify(self, email: str) -> VerifyResult:
        d = self._get("https://api.millionverifier.com/api/v3/", {"api": self.api_key, "email": email})
        return VerifyResult(self.MAP.get(str(d.get("result", "")).lower(), "unknown"), str(d.get("result", "")))


class Reoon(_HttpVerifier):
    """Reoon Email Verifier — tek dogrulama: GET /api/v1/verify?email=&key=&mode=quick|power.

    power: posta kutusu duzeyinde (catch_all, inbox_full, disabled...); quick: hizli kontrol.
    Ucretsiz plan kredi sinirlidir (sayaç: storage/usage.Budget). Durum degerlerinin tam listesi
    belgelerden dogrulanamadi; bilinmeyen deger "unknown" sayilir (ve kredi iade sayilir).
    """
    name, key_attr = "reoon", "REOON_API_KEY"
    URL = "https://emailverifier.reoon.com/api/v1/verify"
    MAP = {"safe": "valid", "valid": "valid", "role_account": "valid", "catch_all": "catch_all",
           "inbox_full": "risky", "invalid": "invalid", "disabled": "invalid", "disposable": "invalid",
           "spamtrap": "invalid", "unknown": "unknown"}

    def __init__(self, api_key: str | None = None, session: requests.Session | None = None, mode: str | None = None):
        super().__init__(api_key, session)
        self.mode = mode or config.REOON_MODE

    def verify(self, email: str) -> VerifyResult:
        d = self._get(self.URL, {"email": email, "key": self.api_key, "mode": self.mode})
        raw = str(d.get("status", "")).lower()
        if raw == "error" or "reason" in d and not raw:
            reason = str(d.get("reason", ""))
            if re.search(r"credit|limit|quota", reason, re.I):
                self.exhausted = True
            return VerifyResult("unknown", reason or "error")
        status = self.MAP.get(raw, "unknown")
        if status == "valid" and d.get("is_catch_all") is True:
            status = "catch_all"
        return VerifyResult(status, raw)


class ZeroBounce(_HttpVerifier):
    name, key_attr = "zerobounce", "ZEROBOUNCE_API_KEY"
    MAP = {"valid": "valid", "catch-all": "catch_all", "invalid": "invalid", "spamtrap": "invalid",
           "abuse": "invalid", "do_not_mail": "invalid", "unknown": "unknown"}

    def verify(self, email: str) -> VerifyResult:
        d = self._get("https://api.zerobounce.net/v2/validate", {"api_key": self.api_key, "email": email})
        return VerifyResult(self.MAP.get(str(d.get("status", "")).lower(), "unknown"), str(d.get("status", "")))


class MeteredVerifier(EmailVerifier):
    """Ucretli dogrulayiciyi kota sayacina (Budget) baglar. Limit dolunca 'unverified' doner."""

    def __init__(self, inner: EmailVerifier, budget) -> None:
        self.inner, self.budget = inner, budget
        self.name = inner.name
        self.cost_per_check = inner.cost_per_check

    def is_available(self) -> bool:
        return self.inner.is_available()

    def checks_mailbox(self) -> bool:
        return self.inner.checks_mailbox()

    def verify(self, email: str) -> VerifyResult:
        if not SYNTAX_RE.match(email):
            return VerifyResult("invalid", "sozdizimi")  # kredi harcama
        if getattr(self.inner, "exhausted", False) or not self.budget.consume(self.name, "verify"):
            return VerifyResult("unverified", "kredi/limit doldu")
        try:
            res = self.inner.verify(email)
        except CreditsExhausted:
            self.budget.refund(self.name, "verify")
            return VerifyResult("unverified", "saglayici kredisi bitti")
        except requests.RequestException as exc:
            self.budget.refund(self.name, "verify")  # basarisiz istek kredi tuketmez
            return VerifyResult("unverified", f"istek hatasi: {exc.__class__.__name__}")
        if res.status == "unknown":
            self.budget.refund(self.name, "verify")  # saglayici 'unknown' icin krediyi iade eder
            return VerifyResult("unverified", f"belirsiz ({res.detail})")
        return res

    @property
    def exhausted(self) -> bool:
        return getattr(self.inner, "exhausted", False) or self.budget.remaining(self.name, "verify") <= 0


PAID = {c.name: c for c in (MillionVerifier, Reoon, ZeroBounce)}


def get_verifier(name: str | None = None, budget=None) -> EmailVerifier:
    """auto: anahtari olan ilk ucretli servis, yoksa ucretsiz kontrol (MX). none: dogrulama yok.
    budget verilirse ucretli servisler kota sayacina baglanir."""
    name = (name or config.VERIFIER or "auto").lower()
    if name == "none":
        return NoVerifier()
    if name == "free":
        return FreeVerifier()
    if name in PAID:
        v = PAID[name]()
        if not v.is_available():
            raise RuntimeError(f"Dogrulayici '{name}' icin API anahtari .env icinde yok")
        return MeteredVerifier(v, budget) if budget is not None else v
    if name != "auto":
        raise ValueError(f"Bilinmeyen dogrulayici: {name}")
    for cls in PAID.values():
        v = cls()
        if v.is_available():
            return MeteredVerifier(v, budget) if budget is not None else v
    return FreeVerifier()
