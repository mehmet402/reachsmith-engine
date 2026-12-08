"""CSV + Excel (.xlsx) cikti. Ilk 5 sutun Instantly sutun adlari: email, first_name, last_name, company_name, website."""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from storage.models import Company, Contact, LeadEmail

COLUMNS = [
    "email", "first_name", "last_name", "company_name", "website", "domain", "phone", "address", "city",
    "state", "category", "rating", "review_count", "title", "email_status", "email_source", "icp_fit",
    "score", "top_signal", "score_reasons", "signals", "sources", "is_chain", "cost_usd", "found_at",
]
DEFAULT_STATUSES = ("valid", "catch_all", "mx_ok", "unverified")


def build_rows(
    session: Session, run_id: int | None = None, statuses=DEFAULT_STATUSES, include_chains: bool = False,
    min_score: float = 0, min_rating: float | None = None, min_reviews: int | None = None,
    require_decision_maker: bool = False, ephemeral: dict[str, dict] | None = None,
) -> list[dict]:
    """ephemeral: {domain: {rating, review_count}} -- Places verisi DB'de saklanmaz, yalnizca bu calismanin ciktisinda."""
    ephemeral = ephemeral or {}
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
        if c.is_chain and not include_chains:
            continue
        contact = session.get(Contact, le.contact_id) if le.contact_id else None
        if require_decision_maker and not (contact and contact.icp_fit in ("yes", "maybe")):
            continue
        if (c.score or 0) < min_score:
            continue
        eph = ephemeral.get(c.domain, {})
        rating = c.rating if c.rating is not None else eph.get("rating")
        reviews = c.review_count if c.review_count is not None else eph.get("review_count")
        if min_rating is not None and rating is not None and rating < min_rating:
            continue
        if min_reviews is not None and reviews is not None and reviews < min_reviews:
            continue
        total_cost = sum(e.usd for e in c.costs)
        rows.append({
            "email": le.email,
            "first_name": contact.first_name if contact else "",
            "last_name": contact.last_name if contact else "",
            "company_name": c.name, "website": c.website, "domain": c.domain, "phone": c.phone,
            "address": c.address, "city": c.city, "state": c.state, "category": c.category,
            "rating": "" if rating is None else rating,
            "review_count": "" if reviews is None else reviews,
            "title": contact.title if contact else "",
            "email_status": le.status, "email_source": le.email_source,
            "icp_fit": contact.icp_fit if contact else "no",
            "score": c.score if c.score is not None else 0,
            "top_signal": c.top_signal or "", "score_reasons": c.score_reasons or "",
            "signals": ", ".join(s.name for s in c.signals),
            "sources": ", ".join(sorted({s.source for s in c.sources}) or {c.source}),
            "is_chain": "yes" if c.is_chain else "",
            "cost_usd": round(total_cost / max(1, per_company[c.id]), 5),
            "found_at": le.found_at.strftime("%Y-%m-%d %H:%M:%S") if le.found_at else "",
        })
    # skora gore sirali (esitlikte karar vericiye ait adres once)
    rows.sort(key=lambda r: (-float(r["score"]), r["domain"], r["first_name"] == ""))
    return rows


def write_csv(rows: list[dict], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel de dogru acar
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return path


WIDTHS = {"email": 34, "first_name": 12, "last_name": 14, "company_name": 32, "website": 30, "domain": 24,
          "phone": 16, "address": 36, "city": 14, "state": 7, "category": 16, "rating": 8, "review_count": 9,
          "title": 20, "email_status": 12, "email_source": 11, "icp_fit": 8, "score": 8, "top_signal": 46,
          "score_reasons": 60, "signals": 40, "sources": 14, "is_chain": 9, "cost_usd": 10, "found_at": 18}
NUMERIC = {"rating", "review_count", "score", "cost_usd"}


def write_xlsx(rows: list[dict], path: str | Path, info: dict | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(COLUMNS)
    for r in rows:
        ws.append([(float(r[c]) if c in NUMERIC and r[c] != "" else r[c]) for c in COLUMNS])
    head_fill = PatternFill("solid", fgColor="111A16")
    for i, col in enumerate(COLUMNS, 1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = WIDTHS.get(col, 14)
        if col == "cost_usd":
            for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                row[0].number_format = "0.0000"
        if col == "score":
            for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                row[0].number_format = "0.0"
    ws.freeze_panes = "B2"  # baslik + e-posta sutunu sabit
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(2, len(rows) + 1)}"
    ws.row_dimensions[1].height = 22
    if info:
        wi = wb.create_sheet("Info")
        for k, v in {"generated": f"{datetime.now():%Y-%m-%d %H:%M}", **info}.items():
            wi.append([k, str(v)])
        wi.column_dimensions["A"].width = 22
        wi.column_dimensions["B"].width = 80
    wb.save(path)
    return path
