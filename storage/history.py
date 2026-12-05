"""Calistirma gecmisi: python run.py history"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from storage.models import Run


def list_runs(session: Session, limit: int = 30) -> list[Run]:
    return list(session.scalars(select(Run).order_by(Run.id.desc()).limit(limit)))


def format_history(runs: list[Run]) -> str:
    if not runs:
        return "Henuz calistirma yok."
    out = [f"{'#':>3}  {'tarih':<16} {'profil':<18} {'nis / konum':<38} {'kaynak':<13} {'bulunan':>7} {'islenen':>7} {'e-posta':>7}  {'kota/kredi':<34} {'maliyet':>8}"]
    for r in runs:
        usage = json.loads(r.usage_json) if r.usage_json else {}
        u = ", ".join(f"{k} {v}" for k, v in usage.items()) or "-"
        when = r.started_at.strftime("%Y-%m-%d %H:%M") if r.started_at else "-"
        out.append(
            f"{r.id:>3}  {when:<16} {(r.profile or '-')[:18]:<18} {(r.niche + ' / ' + r.location)[:38]:<38} "
            f"{r.source[:13]:<13} {r.found if r.found is not None else '-':>7} {r.processed if r.processed is not None else '-':>7} "
            f"{r.emails_count if r.emails_count is not None else '-':>7}  {u[:34]:<34} "
            f"{'$%.4f' % r.cost_usd if r.cost_usd is not None else '-':>8}")
    return "\n".join(out)
