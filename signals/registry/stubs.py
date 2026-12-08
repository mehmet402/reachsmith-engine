"""Iskelet adapter'lar (KAPALI). 2026-12 arastirmasi (Socrata katalogu + eyalet siteleri):

- AZ: Arizona Corporation Commission eCorp acik/anahtarsiz API ya da acik veri seti sunmuyor (yalniz web formu).
  Kazima yapmiyoruz. Secenek: ACC'den ucretli toplu veri (bulk) talebi. Sehir verileri (or. Mesa) yalniz
  toplam sayi iceriyor, firma bazli degil.
- UT: Utah Division of Corporations icin acik veri seti bulunamadi (opendata.utah.gov katalogunda yok);
  yalniz web arama formu var. Secenek: Utah'in ucretli "business entity data" listesi.
- TX: UYGULANDI -> signals/registry/texas.py (data.texas.gov Active Franchise Taxpayers).
"""
from __future__ import annotations

from signals.registry.base import RegistryRecord, RegistrySource


class _Stub(RegistrySource):
    def is_available(self) -> bool:
        return False  # uygulanmadi

    def lookup(self, company_name: str, city: str = "") -> RegistryRecord | None:
        raise NotImplementedError(f"{self.state} sicil adapter'i henuz uygulanmadi")


class ArizonaRegistry(_Stub):
    state = "AZ"


class UtahRegistry(_Stub):
    state = "UT"


