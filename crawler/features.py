"""Sayfa HTML'inden ucretsiz sinyal ozellikleri (ek istek yok; zaten taranan sayfadan)."""
from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup

CHAT_VENDORS = ("intercom", "drift.com", "driftt.com", "tawk.to", "livechatinc", "crisp.chat", "tidio",
                "zopim", "zendesk", "olark", "podium", "birdeye", "smith.ai", "chatra", "freshchat",
                "userlike", "livehelpnow", "ngage", "hubspot.com/conversations", "chat-widget", "livechat")
BOOKING_VENDORS = ("calendly", "acuityscheduling", "squareup.com/appointments", "setmore", "booksy",
                   "simplybook", "youcanbook.me", "schedulicity", "mindbody", "opentable", "resy.com",
                   "vagaro", "appointy", "zocdoc", "lawmatics", "meetings.hubspot", "tidycal", "cal.com",
                   "housecallpro", "jobber.com", "servicetitan", "square.site", "clio.com/grow")
BOOKING_TEXT = re.compile(
    r"\b(book (an? )?(appointment|online|now|a (call|consultation|demo|visit|service))|"
    r"schedule (an? )?(appointment|consultation|call|service|visit|walk-?through|demo)|"
    r"online (booking|scheduling|reservations?))\b", re.I)
HIRING_TEXT = re.compile(r"\b(now hiring|we(?:'|’)re hiring|we are hiring|open positions|current openings|"
                         r"job openings|positions available|apply now|join our team)\b", re.I)
NO_OPENINGS = re.compile(r"\bno (?:current |open )?(?:job )?(?:openings|positions|vacancies)\b|"
                         r"\bnot (?:currently )?hiring\b", re.I)
JOB_BOARDS = ("indeed.com", "ziprecruiter", "applicantpro", "jazzhr", "workable", "bamboohr", "paylocity",
              "paycomonline", "greenhouse.io", "lever.co", "jobvite", "recruitee", "isolvedhire", "adp.com/recruit")
CAREERS_HREF = re.compile(r"(careers?|jobs?|join-?(our-?team|us)|employment|work-?(with|for)-?us|hiring)", re.I)
FRANCHISE_TEXT = re.compile(r"(franchise opportunit|own a franchise|become a franchis|franchisee|franchise owner|"
                            r"franchising|independently owned and operated)", re.I)
LOCATION_PATH = re.compile(r"/(locations?|branches|offices)/[^/?#]+", re.I)
COPYRIGHT = re.compile(r"(?:©|&copy;|copyright)[^0-9]{0,40}((?:19|20)\d{2})(?:\s*[-–—]\s*((?:19|20)\d{2}))?", re.I)


def copyright_year(text: str, max_year: int | None = None) -> int | None:
    max_year = max_year or datetime.now().year + 1
    years = []
    for m in COPYRIGHT.finditer(text):
        for g in m.groups():
            if g and int(g) <= max_year:
                years.append(int(g))
    return max(years) if years else None


def page_features(soup: BeautifulSoup, html: str, text: str, headers: dict | None = None) -> dict:
    """soup: script/style'lari hala icerenen kopya."""
    low = html.lower()
    forms = 0
    for f in soup.find_all("form"):
        if (f.get("role") or "").lower() == "search" or "search" in " ".join(f.get("class") or []).lower():
            continue
        fields = [i for i in f.find_all(["input", "textarea", "select"])
                  if (i.get("type") or "text").lower() not in ("hidden", "submit", "button", "search", "checkbox", "radio")]
        if f.find("textarea") or len(fields) >= 2:
            forms += 1
    hrefs = [a["href"] for a in soup.find_all("a", href=True)]
    careers_links = [a["href"] for a in soup.find_all("a", href=True)
                     if CAREERS_HREF.search(a["href"]) or CAREERS_HREF.search(a.get_text(" ", strip=True)[:40])]
    loc_links = {LOCATION_PATH.search(h).group(0).lower() for h in hrefs if LOCATION_PATH.search(h)}
    return {
        "contact_form": forms > 0,
        "chat_widget": any(v in low for v in CHAT_VENDORS),
        "booking": any(v in low for v in BOOKING_VENDORS) or bool(BOOKING_TEXT.search(text)),
        "viewport": bool(soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})),
        "copyright_year": copyright_year(text),
        "careers_link": bool(careers_links),
        "hiring_text": bool(HIRING_TEXT.search(text)),
        "no_openings_text": bool(NO_OPENINGS.search(text)),
        "job_board_link": any(b in low for b in JOB_BOARDS),
        "franchise_text": bool(FRANCHISE_TEXT.search(text)),
        "franchise_link": any("franchise" in h.lower() for h in hrefs),
        "location_links": len(loc_links),
        "last_modified": (headers or {}).get("Last-Modified", ""),
    }
