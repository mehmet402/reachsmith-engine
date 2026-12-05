"""Iskelet adapter'lar (KAPALI). Her biri icin yapilacak is:

- AZ: Arizona Corporation Commission eCorp aramasi acik/anahtarsiz bir API sunmuyor (web formu);
  kazima yerine toplu veri dosyasi (bulk) ya da veri sozlesmesi gerekir -> ssartlar netlesince.
- UT: Utah Division of Corporations; data.utah.gov'da is kayitlari veri seti var mi kontrol et (Socrata olabilir).
- TX: Texas Comptroller/SOS; data.texas.gov Socrata veri setleri (ornegin franchise tax permit sahipleri)
  Colorado adapter'i gibi yazilabilir (veri seti kimligi + alan adlari dogrulanmali).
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


class TexasRegistry(_Stub):
    state = "TX"
