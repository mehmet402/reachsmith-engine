"""Firma sitesini tarar: ana sayfa + about/team/contact; e-posta, metin, JSON-LD toplar."""
from __future__ import annotations

import html as htmllib
import json
import re
from dataclasses import asdict, dataclass, field
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from crawler.features import page_features
from crawler.fetcher import RETRYABLE, PoliteFetcher
from sources.base import domain_of

MAX_EXTRA_PAGES = 5
# Sayfa turu -> URL/metin anahtar kelimeleri (nis bagimsiz)
PAGE_KEYWORDS = {
    "contact": ("contact", "reach-us", "get-in-touch"),
    "about": ("about", "who-we-are", "our-story", "company", "history"),
    "careers": ("careers", "career", "join-our-team", "join-us", "employment", "work-with-us", "hiring", "jobs"),
    "team": ("team", "staff", "leadership", "people", "attorneys", "lawyers", "management",
             "meet", "our-people", "professionals", "owner", "founder", "principal"),
}
GUESS_PATHS = {"contact": ("/contact", "/contact-us"), "about": ("/about", "/about-us"), "team": ("/team", "/our-team")}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,24}")
_OBFUSCATED = [
    (re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.I), "@"),
    (re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.I), "."),
]
BAD_TLDS = {"png", "jpg", "jpeg", "gif", "webp", "svg", "css", "js", "ico", "woff", "woff2", "pdf"}
JUNK_DOMAINS = {"example.com", "domain.com", "yourdomain.com", "email.com", "sentry.io", "wixpress.com",
                "sentry-next.wixpress.com", "godaddy.com", "test.com", "mysite.com", "company.com"}
JUNK_LOCALS = {"you", "your", "name", "yourname", "user", "username", "email", "example", "test", "john.doe"}


@dataclass
class Page:
    url: str
    kind: str
    text: str
    jsonld: list[dict] = field(default_factory=list)
    features: dict = field(default_factory=dict)


@dataclass
class SiteData:
    website: str
    pages: list[Page] = field(default_factory=list)
    emails: dict[str, str] = field(default_factory=dict)  # email -> kaynak URL
    org: dict[str, str] = field(default_factory=dict)  # name / phone / address (JSON-LD, baslik)
    ok: bool = False
    https: bool = False
    final_url: str = ""
    error: str = ""  # acilamadiysa neden: conn|ssl|timeout|captcha|status:403|robots...

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SiteData":
        pages = [Page(**p) for p in d.get("pages", [])]
        return cls(**{**d, "pages": pages})

    @property
    def features(self) -> dict:
        """Tum sayfalardaki ozelliklerin birlesimi (bool: herhangi biri, sayi: max)."""
        out: dict = {}
        for p in self.pages:
            for k, v in p.features.items():
                if isinstance(v, bool):
                    out[k] = out.get(k, False) or v
                elif isinstance(v, int) and v is not None:
                    out[k] = max(out.get(k) or 0, v)
                elif v:
                    out.setdefault(k, v)
        return out


def extract_emails(text: str) -> set[str]:
    text = htmllib.unescape(text)
    for rx, rep in _OBFUSCATED:
        text = rx.sub(rep, text)
    found = set()
    for m in EMAIL_RE.findall(text):
        e = unquote(m).lower().strip(".")
        local, _, dom = e.partition("@")
        tld = dom.rsplit(".", 1)[-1]
        if tld in BAD_TLDS or dom in JUNK_DOMAINS or local in JUNK_LOCALS or ".." in e:
            continue
        if re.search(r"\d+x\.", dom) or re.fullmatch(r"[0-9a-f]{16,}", local):  # img@2x, hash
            continue
        found.add(e)
    return found


def _walk_jsonld(node, out: list[dict]) -> None:
    if isinstance(node, list):
        for n in node:
            _walk_jsonld(n, out)
    elif isinstance(node, dict):
        out.append(node)
        for v in node.values():
            if isinstance(v, (dict, list)):
                _walk_jsonld(v, out)


def parse_jsonld(soup: BeautifulSoup) -> list[dict]:
    out: list[dict] = []
    for tag in soup.find_all("script", type=lambda t: t and "ld+json" in t):
        try:
            _walk_jsonld(json.loads(tag.string or tag.get_text() or ""), out)
        except (ValueError, TypeError):
            continue
    return out


def _types(node: dict) -> set[str]:
    t = node.get("@type", [])
    return {t} if isinstance(t, str) else set(map(str, t))


def _address_str(addr) -> str:
    if isinstance(addr, str):
        return addr
    if isinstance(addr, dict):
        parts = [addr.get(k, "") for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode")]
        return ", ".join(p for p in parts if p)
    return ""


def org_from_jsonld(nodes: list[dict]) -> dict[str, str]:
    for n in nodes:
        ts = _types(n)
        if ts & {"Organization", "LocalBusiness", "LegalService", "ProfessionalService", "Attorney",
                 "HomeAndConstructionBusiness", "Store"} or any(t.endswith("Business") for t in ts):
            info = {"name": str(n.get("name") or ""), "phone": str(n.get("telephone") or ""),
                    "address": _address_str(n.get("address"))}
            if any(info.values()):
                return info
    return {}


def _soup_text(soup: BeautifulSoup) -> str:
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    text = soup.get_text("\n")
    return "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())


def classify_links(soup: BeautifulSoup, base_url: str, site_domain: str) -> dict[str, str]:
    """Aynı siteden about/team/contact bağlantılarını kind -> URL olarak döndürür."""
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        url = urljoin(base_url, href).split("#")[0]
        pu = urlparse(url)
        if pu.scheme not in ("http", "https") or domain_of(url) != site_domain:
            continue
        hay = (pu.path + " " + a.get_text(" ")).lower()
        for kind, kws in PAGE_KEYWORDS.items():
            if kind not in found and any(k in hay for k in kws) and pu.path.count("/") <= 3:
                found[kind] = url
    return found


def candidate_urls(website: str) -> list[str]:
    """Ana sayfa icin denenecek adresler: verilen, https/http degisimi, www ekli/eksik (en fazla 4)."""
    w = website.strip()
    if "://" not in w:
        w = "https://" + w
    p = urlparse(w)
    host = p.netloc
    alt_host = host[4:] if host.startswith("www.") else "www." + host
    out = [w]
    for scheme, h, pth in (("https", host, "/"), ("https", alt_host, "/"), ("http", host, "/"), ("http", alt_host, "/")):
        u = f"{scheme}://{h}{pth}"
        if u.rstrip("/") not in {x.rstrip("/") for x in out}:
            out.append(u)
    return out[:5]


def crawl_site(fetcher: PoliteFetcher, website: str) -> SiteData:
    data = SiteData(website=website)
    resp = None
    for url in candidate_urls(website):
        resp = fetcher.get(url)
        if resp is not None or fetcher.last_error not in RETRYABLE:
            break  # basarili ya da engel (robots/captcha/403): baska varyant deneme, saygi goster
    if resp is None:
        data.error = fetcher.last_error or "unknown"
        return data
    data.ok = True
    final_url = resp.url
    data.final_url = final_url
    data.https = final_url.lower().startswith("https://")
    site_domain = domain_of(final_url)
    visited: set[str] = set()

    def add_page(r, url: str, kind: str) -> BeautifulSoup:
        soup = BeautifulSoup(r.text, "lxml")
        jl = parse_jsonld(soup)
        for a in soup.find_all("a", href=True):  # mailto: baglantilari (metin silinmeden once)
            if a["href"].lower().startswith("mailto:"):
                for e in extract_emails(unquote(a["href"][7:].split("?")[0])):
                    data.emails.setdefault(e, url)
        links_soup = BeautifulSoup(str(soup), "lxml")
        text = _soup_text(soup)
        for e in extract_emails(text):
            data.emails.setdefault(e, url)
        feats = page_features(links_soup, r.text, text, r.headers)
        data.pages.append(Page(url=url, kind=kind, text=text, jsonld=jl, features=feats))
        if not data.org:
            data.org = org_from_jsonld(jl)
            if not data.org.get("name") and (t := links_soup.find("meta", property="og:site_name")):
                data.org["name"] = t.get("content", "")
        visited.add(url.rstrip("/"))
        return links_soup

    home_soup = add_page(resp, final_url, "home")
    links = classify_links(home_soup, final_url, site_domain)
    for kind in ("contact", "about", "team"):  # bulunamayanlar (careers tahmin edilmez) icin yaygin yollari tahmin et
        if kind not in links:
            for path in GUESS_PATHS[kind][:1]:
                links[kind] = urljoin(final_url, path)
    for kind, url in list(links.items())[:MAX_EXTRA_PAGES]:
        if url.rstrip("/") in visited:
            continue
        r = fetcher.get(url)
        if r is not None and domain_of(r.url) == site_domain and r.url.rstrip("/") not in visited:
            add_page(r, r.url, kind)
    return data
