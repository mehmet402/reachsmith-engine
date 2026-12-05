"""Uctan uca akis: kaynak -> site tarama -> karar verici -> e-posta -> dogrulama -> kayit -> CSV."""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session, sessionmaker

from crawler.fetcher import PoliteFetcher
from crawler.site import crawl_site
from email_finder.finder import EmailFinder
from email_finder.verifier import EmailVerifier
from extract.decision_maker import find_decision_maker
from sources.base import Company as SrcCompany
from sources.base import LeadSource
from storage.db import known_domains
from storage.export import DEFAULT_STATUSES, build_rows, write_csv
from storage.models import Company, Contact, CostEvent, LeadEmail, Run

log = logging.getLogger(__name__)


@dataclass
class RunStats:
    run_id: int = 0
    found: int = 0
    duplicates: int = 0
    processed: int = 0
    crawl_ok: int = 0
    names_found: int = 0
    decision_makers_yes: int = 0
    with_email: int = 0
    emails_by_status: Counter = field(default_factory=Counter)
    emails_by_source: Counter = field(default_factory=Counter)
    errors: int = 0
    robots_blocked: int = 0
    cost_places: float = 0.0
    cost_verify: float = 0.0
    csv_rows: int = 0
    csv_path: str = ""

    @property
    def total_cost(self) -> float:
        return self.cost_places + self.cost_verify

    @property
    def cost_per_lead(self) -> float:
        return self.total_cost / self.csv_rows if self.csv_rows else 0.0


def _fallback_name(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ").title()


def _apply_site_info(company: SrcCompany, org: dict) -> None:
    """Places kaynaklı (restricted) kayitlarda place_id disindaki alanlar saklanmaz;
    ad/telefon/adres firmanin kendi sitesinden doldurulur."""
    if not company.restricted:
        return
    company.name = org.get("name") or _fallback_name(company.domain)
    company.phone = org.get("phone", "")
    company.address = org.get("address", "")
    company.rating = None
    company.review_count = None
    company.lat = company.lon = None


def process_company(
    session: Session, run: Run, src: SrcCompany, fetcher: PoliteFetcher, finder: EmailFinder,
    verify_cost_each: float, places_share: float, stats: RunStats,
) -> None:
    site = crawl_site(fetcher, src.website)
    _apply_site_info(src, site.org)
    dm = find_decision_maker(site)
    checks_before = finder.checks
    leads = finder.find(site.emails, src.domain, dm if dm.first_name else None)
    verify_usd = (finder.checks - checks_before) * verify_cost_each

    company = Company(
        domain=src.domain, run_id=run.id, name=src.name, website=src.website, phone=src.phone,
        address=src.address, city=src.city, state=src.state, category=src.category,
        rating=src.rating, review_count=src.review_count, source=src.source, source_id=src.source_id,
        crawl_ok=site.ok,
    )
    session.add(company)
    session.flush()
    contact = None
    if dm.first_name:
        contact = Contact(company_id=company.id, first_name=dm.first_name, last_name=dm.last_name,
                          title=dm.title, icp_fit=dm.icp_fit, reason=dm.reason, extract_source=dm.source)
        session.add(contact)
        session.flush()
    for lead in leads:
        session.add(LeadEmail(
            company_id=company.id, contact_id=contact.id if contact and lead.for_decision_maker else None,
            email=lead.email, status=lead.status, email_source=lead.source, pattern=lead.pattern,
            is_role=lead.is_role, for_decision_maker=lead.for_decision_maker, detail=lead.detail))
        stats.emails_by_status[lead.status] += 1
        stats.emails_by_source[lead.source] += 1
    if places_share:
        session.add(CostEvent(company_id=company.id, run_id=run.id, kind="places", units=1, usd=places_share))
    session.add(CostEvent(company_id=company.id, run_id=run.id, kind="verify",
                          units=finder.checks - checks_before, usd=verify_usd))
    session.add(CostEvent(company_id=company.id, run_id=run.id, kind="llm", units=0, usd=0.0))  # kural tabanli: 0
    session.commit()

    stats.processed += 1
    stats.crawl_ok += site.ok
    stats.names_found += bool(dm.first_name)
    stats.decision_makers_yes += dm.icp_fit == "yes"
    stats.with_email += any(l.status in DEFAULT_STATUSES for l in leads)
    stats.cost_verify += verify_usd
    stats.cost_places += places_share


def run_pipeline(
    niche: str, location: str, limit: int, source: LeadSource, verifier: EmailVerifier,
    session_factory: sessionmaker[Session], fetcher: PoliteFetcher | None = None,
    out_path: str | None = None, statuses=DEFAULT_STATUSES, progress=print,
) -> RunStats:
    fetcher = fetcher or PoliteFetcher()
    stats = RunStats()
    with session_factory() as session:
        run = Run(niche=niche, location=location, source=source.name, verifier=verifier.name, limit=limit)
        session.add(run)
        session.commit()
        stats.run_id = run.id

        progress(f"[{source.name}] '{niche}' / '{location}' araniyor (limit {limit})...")
        found = source.search(niche, location, limit * 2)  # tekrarlar elenince yine limit dolsun
        stats.found = len(found)
        known = known_domains(session)
        fresh = []
        for c in found:
            if c.domain in known:
                stats.duplicates += 1
            elif c.domain not in {x.domain for x in fresh}:
                fresh.append(c)
        fresh = fresh[:limit]  # asla limitin ustune cikma
        progress(f"{stats.found} firma bulundu, {stats.duplicates} tekrar (DB'de var), {len(fresh)} islenecek.")

        finder = EmailFinder(verifier)
        places_share = source.cost_usd / len(fresh) if fresh else 0.0
        for i, c in enumerate(fresh, 1):
            try:
                process_company(session, run, c, fetcher, finder, verifier.cost_per_check, places_share, stats)
                progress(f"  {i}/{len(fresh)} {c.domain}")
            except Exception as exc:  # tek firma tum calismayi durdurmasin
                session.rollback()
                stats.errors += 1
                log.exception("Firma islenemedi: %s", c.domain)
                progress(f"  {i}/{len(fresh)} {c.domain} HATA: {exc}")
        stats.robots_blocked = fetcher.blocked_by_robots

        run.finished_at = datetime.now(timezone.utc)
        session.commit()
        rows = build_rows(session, run.id, statuses)
        stats.csv_rows = len(rows)
        if out_path:
            stats.csv_path = str(write_csv(rows, out_path))
    return stats


def format_summary(stats: RunStats) -> str:
    n = stats.processed or 1
    return "\n".join([
        f"Calisma #{stats.run_id}",
        f"  Bulunan firma: {stats.found} (tekrar: {stats.duplicates}) | Islenen: {stats.processed} | Hata: {stats.errors}",
        f"  Site acilan: {stats.crawl_ok} | robots.txt engeli: {stats.robots_blocked}",
        f"  Isim bulunan: {stats.names_found} ({stats.names_found / n:.0%}) | Karar verici 'yes': {stats.decision_makers_yes}",
        f"  E-postasi olan firma: {stats.with_email} ({stats.with_email / n:.0%})",
        f"  E-postalar durum: {dict(stats.emails_by_status)} | kaynak: {dict(stats.emails_by_source)}",
        f"  Maliyet: toplam ${stats.total_cost:.4f} (places ${stats.cost_places:.4f}, dogrulama ${stats.cost_verify:.4f}, LLM $0)",
        f"  CSV satiri: {stats.csv_rows} | lead basi maliyet: ${stats.cost_per_lead:.4f}",
        f"  CSV: {stats.csv_path or '-'}",
    ])
