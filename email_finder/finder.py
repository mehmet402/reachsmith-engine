"""Sitede bulunan e-postalar + kalip uretimi; secilen dogrulayici ile kontrol."""
from __future__ import annotations

import re
from dataclasses import dataclass

from email_finder.patterns import PATTERNS, generate_candidates, is_role_address
from email_finder.verifier import EmailVerifier
from extract.decision_maker import DecisionMaker
from sources.base import domain_of

FREEMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com", "msn.com"}
GOOD_STATUSES = {"valid", "catch_all", "mx_ok"}


@dataclass
class EmailLead:
    email: str
    status: str
    source: str  # website | pattern
    pattern: str = ""
    is_role: bool = False
    for_decision_maker: bool = False
    detail: str = ""


def _on_domain(email: str, company_domain: str) -> bool:
    d = email.split("@", 1)[1]
    return d == company_domain or d.endswith("." + company_domain) or d in FREEMAIL


def infer_pattern(site_emails: list[str], company_domain: str) -> str | None:
    """Sitedeki kisisel adreslerden alan adinin kalibini tahmin et."""
    for e in site_emails:
        local, dom = e.split("@", 1)
        if dom != company_domain or is_role_address(e):
            continue
        if re.fullmatch(r"[a-z]{2,}\.[a-z]{2,}", local):
            return "first.last"
        if re.fullmatch(r"[a-z]{2,}_[a-z]{2,}", local):
            return "first_last"
        if re.fullmatch(r"[a-z]\.[a-z]{2,}", local):
            return "f.last"
        if re.fullmatch(r"[a-z]{2,}", local):
            return "first"
    return None


def _matches_person(email: str, dm: DecisionMaker) -> bool:
    local = email.split("@")[0]
    first, last = dm.first_name.lower(), dm.last_name.lower()
    return bool(first) and (local == first or local.startswith(first + ".") or local.startswith(first + "_")
                            or (last and local in {first + last, first[0] + last, first + last[0], last}))


class EmailFinder:
    def __init__(self, verifier: EmailVerifier, max_pattern_checks: int = 4) -> None:
        self.verifier = verifier
        self.max_pattern_checks = max_pattern_checks
        self.checks = 0  # yapilan dogrulama sayisi (maliyet icin)

    def _verify(self, email: str):
        self.checks += 1
        return self.verifier.verify(email)

    def find(self, site_emails: dict[str, str], company_domain: str, dm: DecisionMaker | None) -> list[EmailLead]:
        leads: list[EmailLead] = []
        have: set[str] = set()
        for email in site_emails:
            if not _on_domain(email, company_domain):
                continue
            r = self._verify(email)
            leads.append(EmailLead(
                email, r.status, "website", is_role=is_role_address(email),
                for_decision_maker=bool(dm and dm.first_name and _matches_person(email, dm)), detail=r.detail))
            have.add(email)
        has_dm = dm is not None and dm.first_name and dm.icp_fit in ("yes", "maybe")
        if has_dm and not any(l.for_decision_maker and l.status in GOOD_STATUSES for l in leads):
            leads += self._pattern_leads(dm, company_domain, list(site_emails), have)
        return sorted(leads, key=lambda l: (not l.for_decision_maker, l.is_role, l.source != "website"))

    def _pattern_leads(self, dm: DecisionMaker, domain: str, site_emails: list[str], have: set[str]) -> list[EmailLead]:
        cands = [(e, p) for e, p in generate_candidates(dm.first_name, dm.last_name, domain) if e not in have]
        favored = infer_pattern(site_emails, domain)
        if favored:  # sitedeki kalıp öne
            cands.sort(key=lambda c: c[1] != favored)
        out: list[EmailLead] = []
        if not self.verifier.checks_mailbox():
            # Ucretsiz mod: posta kutusu kontrol edilemez -> sadece MX gecen en olasi TEK tahmin.
            if cands:
                email, pat = cands[0]
                r = self._verify(email)
                if r.status in GOOD_STATUSES:
                    out.append(EmailLead(email, r.status, "pattern", pat, for_decision_maker=True,
                                         detail="tahmin; posta kutusu dogrulanmadi"))
            return out
        for email, pat in cands[: self.max_pattern_checks]:
            r = self._verify(email)
            if r.status == "valid":
                out.append(EmailLead(email, "valid", "pattern", pat, for_decision_maker=True, detail=r.detail))
                break
            if r.status == "catch_all":  # alan adi her seyi kabul ediyor: tek tahmin yeter
                out.append(EmailLead(email, "catch_all", "pattern", pat, for_decision_maker=True, detail=r.detail))
                break
        return out
