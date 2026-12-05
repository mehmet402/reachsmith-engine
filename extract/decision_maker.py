"""Kural tabanli karar verici cikarma (LLM yok, ucretsiz).

Kaynaklar (guvenilirlik sirasiyla): JSON-LD Person/founder, sayfa metninde "Ad, Unvan" kalıpları,
komsu satirlar (kart yapisi), "Founded by ..." cumleleri, son care: sitede bulunan kisisel e-posta.
icp_fit: unvan seviyesine gore yes (sahip/kurucu/baskan/yonetici ortak) | maybe | no (isim bulunamadi).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from crawler.site import Page, SiteData
from email_finder.patterns import is_role_address

TIER1 = ["co-owner", "co-founder", "cofounder", "founder", "owner", "president", "ceo",
         "chief executive officer", "principal attorney", "principal", "managing partner",
         "managing member", "managing director", "managing attorney", "proprietor",
         "founding partner", "founding member", "owner/operator"]
TIER2 = ["senior partner", "name partner", "partner", "vice president", "vp", "general manager",
         "director of operations", "operations manager", "office manager", "director", "coo",
         "regional manager", "branch manager", "administrator"]
_ALT = "|".join(re.escape(t) for t in sorted(TIER1 + TIER2, key=len, reverse=True))
_ONE = rf"(?<![A-Za-z])(?:{_ALT})(?![A-Za-z])"
TITLE_RE = re.compile(rf"{_ONE}(?:\s*(?:&|and|/|,)\s*{_ONE})*", re.I)

_TOK = r"(?:O['’]|D['’])?[A-Z][a-z]+(?:[A-Z][a-z]+)?(?:-[A-Z][a-z]+)?"
NAME_RE = re.compile(rf"(?:(?:Dr|Mr|Mrs|Ms)\.?[ \t]+)?({_TOK}(?:[ \t]+[A-Z]\.?)?(?:[ \t]+{_TOK}){{1,3}})")  # isim satir atlamaz
CRED_RE = re.compile(r",?\s*\b(Esq|J\.?D|CPA|MBA|PE|LL\.?M|PhD|MD|CPCU|CLU)\b\.?", re.I)
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

STOP = set("""
our the team about contact us meet welcome home services service law firm group llc inc corp company
cleaning commercial janitorial office attorney attorneys lawyer lawyers legal professional professionals
staff leadership management senior junior associate associates paralegal call today free more read learn
get started send message email phone phoenix denver arizona colorado utah texas city state north south
east west and or of for with from at in on to by an a is are was our your we you who what why how
business businesses owner founder president partner director manager principal ceo coo cfo vp vice
chief executive officer managing member general operations regional branch administrator name
years experience since over best top rated reviews review testimonials testimonial clients client
estate planning family criminal defense injury personal bankruptcy immigration employment tax
privacy policy terms conditions copyright rights reserved menu search blog news careers jobs
building facility facilities maintenance janitor custodial residential industrial healthcare
schedule request quote estimate consultation appointment book online pay bill view all see
industry common questions frequently asked network real requests why choose different values mission vision
history story join process approach solutions programs training certified insured licensed bonded
""".split())

SENTENCE_PATTERNS = [
    re.compile(rf"(?:founded|owned|started|established)\s+by\s+(?:Dr\.?\s+)?{NAME_RE.pattern}"),
    re.compile(rf"{NAME_RE.pattern}\s+(?:is|serves as|has served as)\s+(?:the\s+|our\s+|a\s+)?(?:\w+\s+)?"
               rf"(?P<t>{_ONE})", re.I),
    re.compile(rf"{NAME_RE.pattern},?\s+(?:the\s+)?(?P<t>owner|founder|president|ceo)\s+(?:of|at)\b", re.I),
    re.compile(rf"(?P<t>owner|founder|president|ceo)[:,]?\s+{NAME_RE.pattern}", re.I),
]
QUOTE_CHARS = '“”"'


@dataclass
class DecisionMaker:
    first_name: str
    last_name: str
    title: str
    icp_fit: str  # yes | maybe | no
    reason: str
    source: str = ""
    score: float = 0.0

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


def tier_of(title: str) -> int:
    t = title.lower()
    if any(re.search(rf"(?<![a-z]){re.escape(x)}(?![a-z])", t) for x in TIER1):
        return 1
    if any(re.search(rf"(?<![a-z]){re.escape(x)}(?![a-z])", t) for x in TIER2):
        return 2
    return 3


def clean_name(raw: str) -> tuple[str, str] | None:
    """Ham ad -> (first, last) ya da gecersizse None."""
    raw = CRED_RE.sub("", raw)
    raw = re.sub(r"^(?:Dr|Mr|Mrs|Ms)\.?\s+", "", raw.strip())
    toks = [t.strip(".,") for t in raw.split() if t.strip(".,")]
    while toks and toks[-1].lower() in STOP | SUFFIXES:
        toks.pop()
    while toks and toks[0].lower() in STOP:
        toks.pop(0)
    real = [t for t in toks if len(t.rstrip(".")) > 1]
    if len(real) < 2 or len(real) > 3 or any(t.lower() in STOP for t in real):
        return None
    if not all(re.fullmatch(r"[A-Za-z'’\-]+", t) for t in real):
        return None
    return real[0], real[-1]


def _norm_title(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip(" ,-|:").title().replace("Ceo", "CEO").replace("Coo", "COO").replace("Vp", "VP")


def _line_candidates(line: str):
    """Tek satirdan (isim, unvan) ciftleri."""
    if any(q in line for q in QUOTE_CHARS) or len(line) > 140:
        return
    if line.isupper():
        line = line.title()
    for m in TITLE_RE.finditer(line):
        title = m.group(0)
        rest = line[: m.start()] + " | " + line[m.end():]
        best = None
        for nm in NAME_RE.finditer(rest):
            cn = clean_name(nm.group(0))
            if cn:
                best = best or cn  # unvana en yakin degil ama ilk gecerli isim yeterli
        if best:
            yield best, title


def _is_name_only(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if len(line) > 60 or TITLE_RE.search(line):
        return None
    if line.isupper():
        line = line.title()
    m = NAME_RE.fullmatch(CRED_RE.sub("", line).strip(" ,"))
    return clean_name(m.group(0)) if m else None


def _is_title_only(line: str) -> str | None:
    line = line.strip()
    m = TITLE_RE.search(line)
    if not m or len(line) > 45 or any(q in line for q in QUOTE_CHARS) or re.search(r"\d", line):
        return None
    leftover = re.findall(r"[A-Za-z]+", line[: m.start()] + " " + line[m.end():])
    if len(leftover) > 2 or (leftover and leftover[0].lower() in STOP):  # "Our partner network" gibi cumleleri ele
        return None
    return m.group(0)


def candidates_from_text(page: Page) -> list[DecisionMaker]:
    out: list[DecisionMaker] = []
    lines = page.text.splitlines()
    for i, line in enumerate(lines):
        for (first, last), title in _line_candidates(line):
            out.append(DecisionMaker(first, last, _norm_title(title), "", f"'{line[:80]}' ({page.kind})", "text-line"))
        title_only = _is_title_only(line)
        if title_only:
            for j in (i - 1, i + 1):  # kart yapisi: isim ustte/altta
                if 0 <= j < len(lines) and (cn := _is_name_only(lines[j])):
                    out.append(DecisionMaker(cn[0], cn[1], _norm_title(title_only), "",
                                             f"card: '{lines[j]}' / '{line}' ({page.kind})", "text-card"))
    text = "\n".join(ln for ln in lines if not any(q in ln for q in QUOTE_CHARS))  # tanik yorumlari atla
    for rx in SENTENCE_PATTERNS:
        for m in rx.finditer(text):
            name_part = next((g for g in m.groups() if g and re.match(r"[A-Z]", g) and " " in g), None)
            cn = clean_name(name_part) if name_part else None
            if not cn:
                continue
            title = m.groupdict().get("t") or "Owner"
            if re.search(r"(founded|started|established)\s+by", m.group(0), re.I):
                title = "Founder"
            out.append(DecisionMaker(cn[0], cn[1], _norm_title(title), "", f"sentence: '{m.group(0)[:80]}' ({page.kind})", "sentence"))
    return out


def candidates_from_jsonld(page: Page) -> list[DecisionMaker]:
    out: list[DecisionMaker] = []
    for n in page.jsonld:
        t = n.get("@type")
        types = {t} if isinstance(t, str) else set(t or [])
        if "Person" in types and isinstance(n.get("name"), str):
            cn = clean_name(n["name"])
            title = n.get("jobTitle")
            title = title if isinstance(title, str) else ""
            if cn and title:
                out.append(DecisionMaker(cn[0], cn[1], _norm_title(title), "", f"JSON-LD Person ({page.kind})", "jsonld"))
        for key in ("founder", "founders", "owner"):
            val = n.get(key)
            for v in (val if isinstance(val, list) else [val]):
                nm = v.get("name") if isinstance(v, dict) else v if isinstance(v, str) else None
                if nm and (cn := clean_name(nm)):
                    out.append(DecisionMaker(cn[0], cn[1], "Founder" if "found" in key else "Owner", "",
                                             f"JSON-LD {key} ({page.kind})", "jsonld"))
    return out


def candidate_from_email(emails: dict[str, str]) -> DecisionMaker | None:
    """Son care: sitede kisisel gorunen e-posta (first.last@) -> isim."""
    for e in emails:
        local = e.split("@")[0]
        if is_role_address(e):
            continue
        m = re.fullmatch(r"([a-z]{2,})[._]([a-z]{2,})", local)
        if m:
            return DecisionMaker(m.group(1).title(), m.group(2).title(), "", "maybe",
                                 f"isim e-posta adresinden ({e}); unvan bilinmiyor", "email")
    return None


def find_decision_makers(site: SiteData, target_titles: list[str] | None = None) -> list[DecisionMaker]:
    """Puana gore azalan sirali, tekrarsiz aday listesi. Hic aday yoksa bos liste."""
    src_bonus = {"jsonld": 3.0, "text-line": 2.0, "text-card": 1.5, "sentence": 1.0}
    page_bonus = {"team": 1.0, "about": 0.8, "home": 0.3, "contact": 0.2}
    cands: list[DecisionMaker] = []
    for p in site.pages:
        cands += candidates_from_jsonld(p) + candidates_from_text(p)
    best: dict[tuple[str, str], DecisionMaker] = {}
    targets = [t.lower() for t in (target_titles or [])]
    for c in cands:
        tier = tier_of(c.title)
        if tier == 3:
            continue
        kind = c.reason.rsplit("(", 1)[-1].rstrip(")")
        c.score = (3 - tier) * 10 + src_bonus.get(c.source, 0) + page_bonus.get(kind, 0)
        c.icp_fit = "yes" if tier == 1 else "maybe"
        if targets and any(t in c.title.lower() for t in targets):
            c.score += 5  # profildeki hedef unvanlar one cikar
        k = (c.first_name.lower(), c.last_name.lower())
        if k not in best or c.score > best[k].score:
            best[k] = c
    ranked = sorted(best.values(), key=lambda c: -c.score)
    if not ranked and (fb := candidate_from_email(site.emails)):
        ranked = [fb]
    return ranked


def find_decision_maker(site: SiteData, target_titles: list[str] | None = None) -> DecisionMaker:
    ranked = find_decision_makers(site, target_titles)
    if ranked:
        return ranked[0]
    return DecisionMaker("", "", "", "no", "sitede isim+unvan bulunamadi", "none")
