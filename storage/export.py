"""CSV disa aktarma (Instantly'ye yuklenebilir: ilk sutunlar email, first_name, last_name, company_name, website)."""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from storage.models import Company, Contact, LeadEmail

COLUMNS = [
    "email", "first_name", "last_name", "company_name", "website", "domain", "phone", "address", "city",
    "state", "category", "rating", "review_count", "title", "email_status", "email_source", "icp_fit",
    "cost_usd", "found_at",
]
DEFAULT_STATUSES = ("valid", "catch_all", "mx_ok")


def build_rows(session: Session, run_id: int | None = None, statuses=DEFAULT_STATUSES) -> list[dict]:
    q = select(LeadEmail, Company).join(Company, LeadEmail.company_id == Company.id)
    if run_id is not None:
        q = q.where(Company.run_id == run_id)
    q = q.where(LeadEmail.status.in_(statuses)).order_by(Company.id, LeadEmail.id)
    pairs = session.execute(q).all()
    per_company: dict[int, int] = defaultdict(int)
    for _, c in pairs:
        per_company[c.id] += 1
    rows = []
    for le, c in pairs:
        contact = session.get(Contact, le.contact_id) if le.contact_id else None
        total_cost = sum(e.usd for e in c.costs)
        rows.append({
            "email": le.email,
            "first_name": contact.first_name if contact else "",
            "last_name": contact.last_name if contact else "",
            "company_name": c.name, "website": c.website, "domain": c.domain, "phone": c.phone,
            "address": c.address, "city": c.city, "state": c.state, "category": c.category,
            "rating": "" if c.rating is None else c.rating,
            "review_count": "" if c.review_count is None else c.review_count,
            "title": contact.title if contact else "",
            "email_status": le.status, "email_source": le.email_source,
            "icp_fit": contact.icp_fit if contact else "no",
            "cost_usd": round(total_cost / per_company[c.id], 5),
            "found_at": le.found_at.strftime("%Y-%m-%d %H:%M:%S") if le.found_at else "",
        })
    return rows


def write_csv(rows: list[dict], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel de dogru acar
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return path
