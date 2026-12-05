"""Eyalet sirket sicili adapter arayuzu (yeni kurulan firma sinyali)."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

SUFFIX = re.compile(r"\b(llc|l\.l\.c|inc|incorporated|co|corp|corporation|ltd|pc|p\.c|pllc|llp|lllp|company)\b\.?", re.I)


def norm_entity(name: str) -> str:
    name = re.split(r",\s*(delinquent|dissolved|withdrawn|noncompliant)", name, flags=re.I)[0]
    return re.sub(r"[^a-z0-9]+", " ", SUFFIX.sub(" ", name.lower())).strip()


@dataclass
class RegistryRecord:
    name: str
    formed: date
    status: str = ""
    entity_type: str = ""
    city: str = ""

    def months_ago(self, today: date | None = None) -> int:
        today = today or date.today()
        return (today.year - self.formed.year) * 12 + today.month - self.formed.month


class RegistrySource(ABC):
    state: str = ""   # "CO"

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def lookup(self, company_name: str, city: str = "") -> RegistryRecord | None:
        """Firma adina gore en yeni 'Good Standing' kaydi; yoksa None."""
