"""E-posta kalıpları ve rol adresi tespiti."""
from __future__ import annotations

import re
import unicodedata

ROLE_LOCALS = {
    "info", "contact", "office", "admin", "sales", "hello", "hi", "support", "service", "services",
    "billing", "hr", "jobs", "careers", "team", "mail", "help", "enquiries", "inquiries", "inquiry",
    "marketing", "webmaster", "noreply", "no-reply", "customerservice", "accounting", "intake",
    "reception", "scheduling", "bids", "estimates", "quotes", "quote", "orders", "booking", "bookings",
    "general", "operations", "manager", "feedback", "press", "media", "legal", "privacy", "newsletter",
    "hola", "frontdesk", "appointments", "referrals", "clientservices", "customercare",
}

# (ad, sablon) -- sira, genelde B2B'de en yuksek isabet olasiligina gore
PATTERNS: list[tuple[str, str]] = [
    ("first.last", "{first}.{last}"),
    ("first", "{first}"),
    ("flast", "{f}{last}"),
    ("firstlast", "{first}{last}"),
    ("firstl", "{first}{l}"),
    ("first_last", "{first}_{last}"),
    ("f.last", "{f}.{last}"),
    ("last", "{last}"),
    ("last.first", "{last}.{first}"),
]


def is_role_address(email: str) -> bool:
    local = email.split("@", 1)[0].lower()
    return local in ROLE_LOCALS or bool(re.fullmatch(r"(info|sales|support|office|admin)\d*", local))


def _clean(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def generate_candidates(first_name: str, last_name: str, domain: str) -> list[tuple[str, str]]:
    """[(email, kalip_adi)] -- boş parça gerektiren kalıplar atlanır, tekrarlar elenir."""
    first, last = _clean(first_name), _clean(last_name)
    if not first or not domain:
        return []
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name, tpl in PATTERNS:
        if "{last}" in tpl or "{l}" in tpl:
            if not last:
                continue
        local = tpl.format(first=first, last=last, f=first[:1], l=last[:1])
        email = f"{local}@{domain}"
        if email not in seen:
            seen.add(email)
            out.append((email, name))
    return out
