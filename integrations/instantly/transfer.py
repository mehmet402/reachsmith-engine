"""Lead'leri Instantly LEAD LISTESINE (varsayilan) aktar. Dry-run varsayilan; gercek aktarim --confirm ister."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from filters.exclude import ExcludeList
from integrations.instantly.client import CAMPAIGN_STATUS, SAFE_CAMPAIGN_STATUSES, InstantlyClient, InstantlyError

BATCH = 1000
DEFAULT_STATUSES = ("valid", "catch_all", "mx_ok")


def to_lead(row: dict) -> dict:
    """CSV/DB satiri -> Instantly lead (score ve top_signal ozel alan olarak)."""
    lead = {"email": row["email"], "first_name": row.get("first_name") or None, "last_name": row.get("last_name") or None,
            "company_name": row.get("company_name") or None, "website": row.get("website") or None,
            "phone": row.get("phone") or None,
            "custom_variables": {"score": float(row.get("score") or 0), "top_signal": row.get("top_signal") or ""}}
    return {k: v for k, v in lead.items() if v is not None}


@dataclass
class TransferPlan:
    candidates: list[dict] = field(default_factory=list)
    skipped_status: int = 0
    skipped_excluded: int = 0
    skipped_existing: int = 0
    skipped_chain: int = 0
    target: str = ""
    notes: list[str] = field(default_factory=list)


def plan_transfer(rows: list[dict], exclude: ExcludeList, statuses=DEFAULT_STATUSES) -> TransferPlan:
    plan = TransferPlan()
    seen: set[str] = set()
    for r in rows:
        e = r["email"].lower()
        if r.get("email_status") not in statuses:
            plan.skipped_status += 1
        elif r.get("is_chain") == "yes":
            plan.skipped_chain += 1
        elif exclude.blocks_email(e) or exclude.blocks_domain(r.get("domain", "")):
            plan.skipped_excluded += 1
        elif e not in seen:
            seen.add(e)
            plan.candidates.append(r)
    return plan


def run_transfer(client: InstantlyClient, rows: list[dict], exclude: ExcludeList, *, list_name: str = "",
                 list_id: str | None = None, campaign_id: str | None = None, confirm: bool = False,
                 statuses=DEFAULT_STATUSES, log=print) -> TransferPlan:
    """confirm=False: ag istegi ATILMAZ, yalnizca plan gosterilir."""
    if not client.is_available():
        raise InstantlyError("INSTANTLY_API_KEY yok; modul kapali, hicbir sey yapilmadi")
    plan = plan_transfer(rows, exclude, statuses)
    plan.target = f"kampanya {campaign_id}" if campaign_id else (f"liste {list_id}" if list_id else f"yeni liste '{list_name}'")
    log(f"Hedef: {plan.target} | aktarilacak aday: {len(plan.candidates)} | elenen: durum {plan.skipped_status}, "
        f"zincir {plan.skipped_chain}, exclude {plan.skipped_excluded}")
    if not confirm:
        plan.notes.append("DRY-RUN: ag istegi atilmadi. Instantly'de mevcut e-posta kontrolu ve aktarim --confirm ile yapilir.")
        for r in plan.candidates[:10]:
            log(f"  {r['email']:<36} {r.get('company_name', '')[:26]:<26} skor {r.get('score')} | {r.get('top_signal', '')}")
        log(plan.notes[-1])
        return plan
    if campaign_id:  # yalnizca draft/paused; aktif kampanyaya eklemek otomatik mail baslatir
        st = client.campaign_status(campaign_id)
        if st not in SAFE_CAMPAIGN_STATUSES:
            raise InstantlyError(f"Kampanya durumu '{CAMPAIGN_STATUS.get(st, st)}': yalnizca draft/paused kampanyalara "
                                 "eklenebilir (aktif kampanyaya eklenen lead'lere Instantly otomatik mail atar). Islem reddedildi.")
    existing = client.existing_emails([r["email"].lower() for r in plan.candidates])
    todo = [r for r in plan.candidates if r["email"].lower() not in existing]
    plan.skipped_existing = len(plan.candidates) - len(todo)
    log(f"Instantly'de zaten var: {plan.skipped_existing} -> atlanacak; yuklenecek: {len(todo)}")
    if not todo:
        return plan
    if not campaign_id and not list_id:
        list_id = client.create_lead_list(list_name or "Reachsmith leads")
        log(f"Lead listesi olusturuldu: {list_id}")
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        key = hashlib.sha1("|".join(r["email"] for r in batch).encode()).hexdigest()
        res = client.add_leads([to_lead(r) for r in batch], list_id=list_id, campaign_id=campaign_id, idempotency_key=key)
        log(f"  yuklendi: {res.get('leads_uploaded')} / gonderilen {res.get('total_sent')} (atlanan {res.get('skipped_count')})")
    return plan
