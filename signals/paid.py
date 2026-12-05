"""UCRETLI / SARTLARI BELIRSIZ sinyaller: yalnizca iskelet, VARSAYILAN KAPALI.

Neden kapali (ayrinti DECISIONS.md):
- GoogleReviewsText: Places yorum metinleri 'Atmosphere' alanlari (daha pahali SKU) ve saklama kisitli.
- AdLibrary: Meta Ad Library API kimlik dogrulama/uygulama incelemesi ister; Google Ads Transparency icin
  resmi API yok (kazima sartlara aykiri olabilir).
- JobBoards: Indeed/LinkedIn kazima sartlara aykiri (LinkedIn kazima projede yasak); resmi API'ler ucretli/onayli.
Etkinlestirme: ilgili servisin sartlari/anahtari netlestikten sonra `enabled` + anahtar + test.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class PaidSignal(ABC):
    name = ""
    enabled = False  # kodla degistirilmez; .env bayragi + anahtar gerektirir
    reason = ""

    def is_available(self) -> bool:
        return False

    @abstractmethod
    def collect(self, company_name: str, domain: str) -> dict:
        raise NotImplementedError(f"{self.name}: iskelet, kapali ({self.reason})")


class GoogleReviewsText(PaidSignal):
    name, reason = "google_reviews_text", "Atmosphere SKU ucretli + saklama kisiti"

    def collect(self, company_name, domain):
        raise NotImplementedError(self.reason)


class AdLibrary(PaidSignal):
    name, reason = "ad_library", "Meta API onay gerektirir; Google Ads Transparency'de resmi API yok"

    def collect(self, company_name, domain):
        raise NotImplementedError(self.reason)


class JobBoards(PaidSignal):
    name, reason = "job_boards", "Indeed/LinkedIn kazima yasak; resmi API ucretli/onayli"

    def collect(self, company_name, domain):
        raise NotImplementedError(self.reason)


PAID_SIGNALS = [GoogleReviewsText, AdLibrary, JobBoards]
