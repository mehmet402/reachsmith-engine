"""exclude.csv: bu e-postalar ve domainler ciktiya hic girmez (ve domainler taranmaz).

Format: herhangi bir sutunda, satir basina bir deger. '@' iceren deger e-posta, '@x.com' veya
'x.com' alan adidir. Baslik satiri ('email', 'domain'...) ve '#' ile baslayan satirlar atlanir.
"""
from __future__ import annotations

import csv
from pathlib import Path

from sources.base import domain_of

HEADER_WORDS = {"email", "emails", "e-mail", "domain", "domains", "website", "value", "address"}


class ExcludeList:
    def __init__(self, emails: set[str] | None = None, domains: set[str] | None = None) -> None:
        self.emails = emails or set()
        self.domains = domains or set()

    @classmethod
    def load(cls, path: str | Path | None) -> "ExcludeList":
        if not path or not Path(path).exists():
            return cls()
        ex = cls()
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                for cell in row:
                    v = cell.strip().strip('"').lower()
                    if not v or v.startswith("#") or v in HEADER_WORDS:
                        continue
                    ex.add(v)
        return ex

    def add(self, v: str) -> None:
        v = v.strip().lower()
        if v.startswith("@"):
            self.domains.add(domain_of(v[1:]))
        elif "@" in v:
            self.emails.add(v)
        else:
            self.domains.add(domain_of(v))

    def blocks_domain(self, domain: str) -> bool:
        d = domain.lower()
        return d in self.domains or any(d.endswith("." + x) for x in self.domains)

    def blocks_email(self, email: str) -> bool:
        e = email.lower()
        return e in self.emails or self.blocks_domain(e.split("@", 1)[1])

    def __len__(self) -> int:
        return len(self.emails) + len(self.domains)
