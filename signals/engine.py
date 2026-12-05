"""Ucretsiz sinyaller: zaten taranan sayfalardan, Google puan/yorum verisinden ve eyalet sicilinden."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from crawler.site import SiteData


@dataclass
class SignalHit:
    name: str
    detail: dict = field(default_factory=dict)  # ifade sablonuna girer: {year}, {reviews}, {rating}, {months}


def _last_modified_year(header: str) -> int | None:
    m = re.search(r"\b(19|20)\d{2}\b", header or "")
    return int(m.group(0)) if m else None


def compute_signals(
    site: SiteData | None,
    rating: float | None = None,
    review_count: int | None = None,
    registry_months_ago: int | None = None,
    thresholds: dict | None = None,
    now_year: int | None = None,
) -> list[SignalHit]:
    t = {"low_reviews": 25, "low_rating": 4.2, "stale_years": 2, "new_business_months": 24, **(thresholds or {})}
    now_year = now_year or datetime.now().year
    hits: list[SignalHit] = []
    if site is not None and site.ok and site.pages:
        f = site.features
        home = site.pages[0].features
        if not f.get("booking"):
            hits.append(SignalHit("no_online_booking"))
        if not f.get("chat_widget"):
            hits.append(SignalHit("no_live_chat"))
        if not f.get("contact_form"):
            hits.append(SignalHit("no_contact_form"))
        if not home.get("viewport"):
            hits.append(SignalHit("not_mobile_friendly"))
        if not site.https:
            hits.append(SignalHit("no_ssl"))
        hiring = any(
            (p.features.get("hiring_text") or (p.kind == "careers" and p.features.get("job_board_link")))
            and not p.features.get("no_openings_text")
            for p in site.pages
        )
        if hiring:
            hits.append(SignalHit("hiring_open_positions"))
        year = f.get("copyright_year") or _last_modified_year(f.get("last_modified", ""))
        if year and now_year - year >= t["stale_years"]:
            hits.append(SignalHit("stale_site", {"year": year}))
    if review_count is not None and review_count < t["low_reviews"]:
        hits.append(SignalHit("low_reviews", {"reviews": review_count}))
    if rating is not None and 0 < rating < t["low_rating"]:
        hits.append(SignalHit("low_rating", {"rating": rating}))
    if registry_months_ago is not None and registry_months_ago <= t["new_business_months"]:
        hits.append(SignalHit("new_business", {"months": registry_months_ago}))
    return hits
