"""Apollo CSV'sini bizim ciktimizla domain bazinda karsilastirir ve RESULTS.md'ye yazar."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from sources.base import domain_of
from storage.models import Company, LeadEmail

FREEMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com", "msn.com"}


def _find_col(headers: list[str], *needles: str) -> str | None:
    low = {h: h.lower().replace("_", " ").strip() for h in headers}
    for n in needles:  # onceki ipucu daha oncelikli
        for h, l in low.items():
            if n in l:
                return h
    return None


def read_side(path: str | Path) -> dict[str, set[str]]:
    """CSV -> {domain: {e-postalar}}. E-postasi bos olan firmalar da (bos kume ile) listelenir."""
    out: dict[str, set[str]] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        heads = rd.fieldnames or []
        ecol = _find_col(heads, "work email", "email")
        wcol = _find_col(heads, "company website", "website", "domain", "url")
        if not (ecol or wcol):
            raise ValueError(f"{path}: e-posta/website sutunu bulunamadi (sutunlar: {heads})")
        for row in rd:
            email = (row.get(ecol) or "").strip().lower() if ecol else ""
            dom = domain_of(row.get(wcol)) if wcol else ""
            if not dom and "@" in email and email.split("@")[1] not in FREEMAIL:
                dom = email.split("@")[1]
            if not dom:
                continue
            bucket = out.setdefault(dom, set())
            if "@" in email:
                bucket.add(email)
    return out


def ours_from_db(session: Session) -> dict[str, set[str]]:
    out = {c.domain: set() for c in session.scalars(select(Company))}
    for le, c in session.execute(select(LeadEmail, Company).join(Company, LeadEmail.company_id == Company.id)):
        out[c.domain].add(le.email)
    return out


@dataclass
class Comparison:
    apollo_companies: int = 0
    our_companies: int = 0
    common: list[str] = field(default_factory=list)
    both_have_email: list[str] = field(default_factory=list)
    only_apollo_email: list[str] = field(default_factory=list)   # ortak firma: Apollo'da var, bizde yok
    only_our_email: list[str] = field(default_factory=list)      # ortak firma: bizde var, Apollo'da yok
    neither_email: list[str] = field(default_factory=list)
    same_email_domains: int = 0       # her iki tarafta da ayni e-posta bulunan firma
    apollo_only_companies: int = 0    # sadece Apollo'da firma
    our_only_companies: int = 0


def compare(apollo: dict[str, set[str]], ours: dict[str, set[str]]) -> Comparison:
    c = Comparison(apollo_companies=len(apollo), our_companies=len(ours))
    c.common = sorted(set(apollo) & set(ours))
    c.apollo_only_companies = len(set(apollo) - set(ours))
    c.our_only_companies = len(set(ours) - set(apollo))
    for d in c.common:
        a, o = apollo[d], ours[d]
        if a and o:
            c.both_have_email.append(d)
            if a & o:
                c.same_email_domains += 1
        elif a:
            c.only_apollo_email.append(d)
        elif o:
            c.only_our_email.append(d)
        else:
            c.neither_email.append(d)
    return c


def render_markdown(c: Comparison, apollo_name: str, ours_name: str) -> str:
    n = len(c.common) or 1
    return "\n".join([
        f"## Apollo karsilastirmasi ({datetime.now():%Y-%m-%d %H:%M})",
        f"Apollo: `{apollo_name}` | Bizim: `{ours_name}` | eslesme anahtari: domain",
        "",
        "| Olcu | Deger |",
        "|---|---|",
        f"| Apollo'daki firma (domain) | {c.apollo_companies} |",
        f"| Bizdeki firma (domain) | {c.our_companies} |",
        f"| **Ortak firma** | {len(c.common)} |",
        f"| Ortak firmalarda iki tarafta da e-posta var | {len(c.both_have_email)} |",
        f"| - bunlardan en az bir AYNI e-posta | {c.same_email_domains} |",
        f"| Ortak firma: sadece Apollo'da e-posta var | {len(c.only_apollo_email)} |",
        f"| Ortak firma: sadece bizde e-posta var | {len(c.only_our_email)} |",
        f"| Ortak firma: iki tarafta da e-posta yok | {len(c.neither_email)} |",
        f"| Sadece Apollo'daki firma | {c.apollo_only_companies} |",
        f"| Sadece bizdeki firma | {c.our_only_companies} |",
        "",
        f"Ortak firmalarda e-posta kapsami: Apollo {(len(c.both_have_email) + len(c.only_apollo_email)) / n:.0%}, "
        f"biz {(len(c.both_have_email) + len(c.only_our_email)) / n:.0%}.",
        "",
        "Uyari: e-posta kapsami dogruluk degildir; bizim adreslerin bir kismi `mx_ok`/`unverified` olabilir. "
        "Dogrulanmis (valid) orani icin ucretli dogrulayici ile calistirip tekrar karsilastir.",
        "",
        *(["Sadece Apollo'da e-posta olan ortak domainler (ilk 15): " + ", ".join(c.only_apollo_email[:15]), ""] if c.only_apollo_email else []),
        *(["Sadece bizde e-posta olan ortak domainler (ilk 15): " + ", ".join(c.only_our_email[:15]), ""] if c.only_our_email else []),
    ])


def append_to_results(markdown: str, path: str | Path = "RESULTS.md") -> None:
    p = Path(path)
    existing = p.read_text(encoding="utf-8") if p.exists() else ""
    p.write_text(existing.rstrip() + "\n\n" + markdown + "\n", encoding="utf-8")
