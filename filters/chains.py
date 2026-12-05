"""Zincir / franchise tespiti. Varsayilan: isaretle ve ciktidan haric tut."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from crawler.site import SiteData
from storage.models import Company

CHAINS_FILE = Path(__file__).resolve().parent.parent / "data" / "chains.txt"
SUFFIX = re.compile(r"\b(llc|l\.l\.c|inc|co|corp|corporation|ltd|pc|p\.c|pllc|llp|company)\b\.?", re.I)
MIN_REPEAT = 3        # ayni (normalize) isim bu kadar farkli domainde -> zincir
MIN_LOCATION_LINKS = 6  # /locations/<sehir> baglanti sayisi


def norm_name(name: str) -> str:
    n = SUFFIX.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9&]+", " ", n).strip()


def load_known(path: Path = CHAINS_FILE) -> list[str]:
    if not path.exists():
        return []
    return [norm_name(l) for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")]


@dataclass
class ChainVerdict:
    is_chain: bool
    reason: str = ""


class ChainDetector:
    def __init__(self, known: list[str] | None = None) -> None:
        self.known = load_known() if known is None else [norm_name(k) for k in known]

    def check_known(self, name: str, domain: str, brand: str = "") -> ChainVerdict:
        """Tarama oncesi: bilinen marka listesi + OSM brand etiketi."""
        if brand:
            return ChainVerdict(True, f"OSM brand etiketi: {brand}")
        n = f" {norm_name(name)} "
        d = " " + re.sub(r"[^a-z0-9&]+", " ", domain.rsplit(".", 1)[0].lower()) + " "
        d_compact = re.sub(r"[^a-z0-9]", "", domain.rsplit(".", 1)[0].lower())
        for k in self.known:
            if not k:
                continue
            if f" {k} " in n or f" {k} " in d or (len(k) >= 6 and re.sub(r"[^a-z0-9]", "", k) == d_compact):
                return ChainVerdict(True, f"bilinen marka: {k}")
        return ChainVerdict(False)

    @staticmethod
    def check_site(site: SiteData) -> ChainVerdict:
        """Tarama sonrasi: franchise ifadeleri, cok sayida /locations/ baglantisi."""
        f = site.features
        if f.get("franchise_text") and f.get("franchise_link"):
            return ChainVerdict(True, "sitede franchise ifadeleri")
        if f.get("location_links", 0) >= MIN_LOCATION_LINKS:
            return ChainVerdict(True, f"{f['location_links']} ayri sube/konum sayfasi")
        return ChainVerdict(False)

    @staticmethod
    def check_repeat(session: Session, name: str, domain: str) -> ChainVerdict:
        """Ayni isim farkli domainlerde (DB'de) tekrar ediyorsa: sehir bazli sube sitesi olabilir."""
        n = norm_name(name)
        if not n or len(n) < 4:
            return ChainVerdict(False)
        others = [c for c in session.scalars(select(Company).where(Company.domain != domain))
                  if norm_name(c.name or "") == n]
        if len(others) + 1 >= MIN_REPEAT:
            return ChainVerdict(True, f"ayni isim {len(others) + 1} farkli domainde")
        return ChainVerdict(False)
