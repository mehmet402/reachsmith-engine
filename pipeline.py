"""Uctan uca akis: kaynak -> (onbellek) -> exclude/zincir/tekrar -> site tarama -> karar verici ->
e-posta -> dogrulama (kota korumali) -> sinyaller -> skor -> kayit -> CSV + Excel."""
from __future__ import annotations

import json
import logging
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import config
from crawler.fetcher import PoliteFetcher
from crawler.site import SiteData, crawl_site
from email_finder.finder import EmailFinder
from email_finder.verifier import EmailVerifier
from extract.decision_maker import find_decision_maker
from extract.llm import HaikuExtractor
from filters.chains import ChainDetector
from filters.exclude import ExcludeList
from signals.engine import compute_signals
from signals.registry.base import RegistryRecord, RegistrySource, norm_entity
from signals.scoring import load_scoring, score_company
from sources.base import Company as SrcCompany
from sources.base import LeadSource, parse_location
from storage.cache import Cache
from storage.export import DEFAULT_STATUSES, build_rows, write_csv, write_xlsx
from storage.models import Company, CompanySource, Contact, CostEvent, LeadEmail, Run, Signal
from storage.usage import Budget

log = logging.getLogger(__name__)


@dataclass
class RunStats:
    run_id: int = 0
    found: int = 0
    duplicates: int = 0     # DB'de zaten vardi
    merged: int = 0         # ...ve yeni bir kaynaktan geldigi icin kaynaklar birlestirildi
    excluded: int = 0       # exclude.csv
    chains: int = 0
    processed: int = 0
    crawl_ok: int = 0
    names_found: int = 0
    decision_makers_yes: int = 0
    with_email: int = 0
    emails_by_status: Counter = field(default_factory=Counter)
    emails_by_source: Counter = field(default_factory=Counter)
    errors: int = 0
    robots_blocked: int = 0
    crawl_fail: Counter = field(default_factory=Counter)  # acilamayan site nedenleri
    cost_places: float = 0.0
    cost_llm: float = 0.0
    llm_line: str = ""
    cost_verify: float = 0.0
    csv_rows: int = 0
    csv_path: str = ""
    xlsx_path: str = ""
    scores: list = field(default_factory=list)
    signal_counts: Counter = field(default_factory=Counter)
    cache_hits: dict = field(default_factory=dict)
    usage_lines: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    from_cache_search: bool = False

    @property
    def total_cost(self) -> float:
        return self.cost_places + self.cost_verify + self.cost_llm

    @property
    def cost_per_lead(self) -> float:
        return self.total_cost / self.csv_rows if self.csv_rows else 0.0


@dataclass
class Ctx:
    session: Session
    run: Run
    fetcher: PoliteFetcher
    finder: EmailFinder
    verifier: EmailVerifier
    budget: Budget | None
    cache: Cache | None
    exclude: ExcludeList
    chains: ChainDetector
    registry: RegistrySource | None
    scoring: dict
    stats: RunStats
    include_chains: bool = False
    target_titles: list[str] = field(default_factory=list)
    weights: dict = field(default_factory=dict)
    ephemeral: dict = field(default_factory=dict)
    state: str = ""
    city: str = ""
    llm: HaikuExtractor | None = None


def _fallback_name(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ").title()


def _apply_site_info(company: SrcCompany, org: dict) -> None:
    """Places kaynakli (restricted) kayitlarda place_id disindaki alanlar saklanmaz;
    ad/telefon/adres firmanin kendi sitesinden doldurulur."""
    if not company.restricted:
        return
    company.name = org.get("name") or _fallback_name(company.domain)
    company.phone = org.get("phone", "")
    company.address = org.get("address", "")
    company.rating = None
    company.review_count = None
    company.lat = company.lon = None


def merge_known(session: Session, existing: Company, src: SrcCompany, run: Run) -> bool:
    """Ayni domain baska/yeni kaynaktan geldi: tek kayit, kaynaklar birlesir, bos alanlar dolar."""
    have = {(s.source, s.source_id) for s in existing.sources}
    if (existing.source, existing.source_id) not in have and existing.source:
        existing.sources.append(CompanySource(source=existing.source, source_id=existing.source_id, run_id=existing.run_id))
        have.add((existing.source, existing.source_id))
    if (src.source, src.source_id) in have:
        return False
    existing.sources.append(CompanySource(source=src.source, source_id=src.source_id, run_id=run.id))
    if not src.restricted:  # Places alanlari kalici saklanmaz
        for attr in ("phone", "address", "category", "city", "state"):
            if not getattr(existing, attr) and getattr(src, attr):
                setattr(existing, attr, getattr(src, attr))
    session.commit()
    return True


def _registry_months(ctx: Ctx, name: str) -> int | None:
    if not ctx.registry or not name:
        return None
    key = f"registry:{ctx.state}:{norm_entity(name)}:{ctx.city.lower()}"
    cached = ctx.cache.get_json(key, 30) if ctx.cache else None
    if cached is None:
        try:
            rec = ctx.registry.lookup(name, ctx.city)
        except NotImplementedError:
            return None
        cached = {"formed": rec.formed.isoformat(), "name": rec.name} if rec else {}
        if ctx.cache:
            ctx.cache.put_json(key, "registry", cached)
    if not cached:
        return None
    return RegistryRecord(cached["name"], datetime.fromisoformat(cached["formed"]).date()).months_ago()


def _get_site(ctx: Ctx, src: SrcCompany) -> SiteData:
    site = ctx.cache.get_site(src.domain) if ctx.cache else None
    if site is None:
        site = crawl_site(ctx.fetcher, src.website)
        if ctx.cache:
            ctx.cache.put_site(src.domain, site)
    return site


def process_company(ctx: Ctx, src: SrcCompany, places_share: float, known_chain: str = "") -> None:
    s, stats = ctx.session, ctx.stats
    rating, reviews = src.rating, src.review_count  # Places: DB'ye yazilmaz, yalnizca bu calismada sinyal/cikti icin
    ctx.ephemeral[src.domain] = {"rating": rating, "review_count": reviews}
    site = _get_site(ctx, src)
    _apply_site_info(src, site.org)

    chain_reason = known_chain
    if not chain_reason:
        v = ctx.chains.check_site(site) if site.ok else None
        if v and v.is_chain:
            chain_reason = v.reason
        else:
            v = ctx.chains.check_repeat(s, src.name, src.domain)
            chain_reason = v.reason if v.is_chain else ""
    skip_emails = bool(chain_reason) and not ctx.include_chains  # zincir icin kredi harcama

    dm = find_decision_maker(site, ctx.target_titles)
    llm_usd = 0.0
    if not dm.first_name and ctx.llm is not None and ctx.llm.enabled:
        llm_dm, llm_usd = ctx.llm.extract(site)
        if llm_dm is not None:
            dm = llm_dm
    verify_before = ctx.budget.run_usd[ctx.verifier.name] if ctx.budget else 0.0
    checks_before = ctx.finder.checks
    leads = [] if skip_emails else ctx.finder.find(
        site.emails, src.domain, dm if dm.first_name else None, blocked=ctx.exclude.blocks_email)
    n_checks = ctx.finder.checks - checks_before
    verify_usd = (ctx.budget.run_usd[ctx.verifier.name] - verify_before) if ctx.budget \
        else n_checks * ctx.verifier.cost_per_check

    hits = compute_signals(site, rating, reviews, _registry_months(ctx, src.name),
                           thresholds=ctx.scoring.get("thresholds"))
    result = score_company(hits, dm.icp_fit if dm.first_name else "no", [l.status for l in leads],
                           ctx.scoring, ctx.weights)

    company = Company(
        domain=src.domain, run_id=ctx.run.id, name=src.name, website=src.website, phone=src.phone,
        address=src.address, city=src.city, state=src.state, category=src.category,
        rating=src.rating, review_count=src.review_count, source=src.source, source_id=src.source_id,
        crawl_ok=site.ok, is_chain=bool(chain_reason), chain_reason=chain_reason or None,
        score=result.score, score_reasons=result.reasons_text, top_signal=result.top_signal,
        last_seen_at=datetime.now(timezone.utc))
    company.sources.append(CompanySource(source=src.source, source_id=src.source_id, run_id=ctx.run.id))
    for hit, w, phrase in result.hits:
        company.signals.append(Signal(name=hit.name, weight=w, detail=phrase[:300]))
    s.add(company)
    s.flush()
    contact = None
    if dm.first_name:
        contact = Contact(company_id=company.id, first_name=dm.first_name, last_name=dm.last_name,
                          title=dm.title, icp_fit=dm.icp_fit, reason=dm.reason, extract_source=dm.source)
        s.add(contact)
        s.flush()
    for lead in leads:
        s.add(LeadEmail(
            company_id=company.id, contact_id=contact.id if contact and lead.for_decision_maker else None,
            email=lead.email, status=lead.status, email_source=lead.source, pattern=lead.pattern,
            is_role=lead.is_role, for_decision_maker=lead.for_decision_maker, detail=lead.detail))
        stats.emails_by_status[lead.status] += 1
        stats.emails_by_source[lead.source] += 1
    if places_share:
        s.add(CostEvent(company_id=company.id, run_id=ctx.run.id, kind="places", units=1, usd=places_share))
    s.add(CostEvent(company_id=company.id, run_id=ctx.run.id, kind="verify", units=n_checks, usd=verify_usd))
    s.add(CostEvent(company_id=company.id, run_id=ctx.run.id, kind="llm", units=1 if llm_usd else 0, usd=llm_usd))
    s.commit()

    stats.processed += 1
    stats.crawl_ok += site.ok
    if not site.ok:
        stats.crawl_fail[getattr(site, "error", "") or "unknown"] += 1
    stats.chains += bool(chain_reason)
    stats.names_found += bool(dm.first_name)
    stats.decision_makers_yes += dm.icp_fit == "yes"
    stats.with_email += any(l.status in DEFAULT_STATUSES for l in leads)
    stats.cost_verify += verify_usd
    stats.cost_llm += llm_usd
    stats.cost_places += places_share
    stats.scores.append(result.score)
    for h, _, _ in result.hits:
        stats.signal_counts[h.name] += 1


def _save_chain_stub(ctx: Ctx, src: SrcCompany, reason: str) -> None:
    """Bilinen zincir: taramadan/kredi harcamadan isaretli kayit (tekrar degerlendirilmesin)."""
    name = _fallback_name(src.domain) if src.restricted else src.name
    c = Company(domain=src.domain, run_id=ctx.run.id, name=name, website=src.website, city=src.city,
                state=src.state, category="" if src.restricted else src.category, source=src.source,
                source_id=src.source_id, is_chain=True, chain_reason=reason, score=0.0,
                last_seen_at=datetime.now(timezone.utc))
    c.sources.append(CompanySource(source=src.source, source_id=src.source_id, run_id=ctx.run.id))
    ctx.session.add(c)
    ctx.session.commit()
    ctx.stats.chains += 1


def run_pipeline(
    niche: str, location: str, limit: int, source: LeadSource, verifier: EmailVerifier,
    session_factory: sessionmaker[Session], fetcher: PoliteFetcher | None = None,
    out_path: str | None = None, statuses=DEFAULT_STATUSES, progress=print, *,
    budget: Budget | None = None, exclude: ExcludeList | None = None, cache: Cache | None = None,
    registry: RegistrySource | None = None, profile=None, include_chains: bool = False,
    xlsx_path: str | None = None, hints: dict | None = None, scoring: dict | None = None,
    stats: RunStats | None = None, grid: int = 1, llm: HaikuExtractor | None = None,
) -> RunStats:
    fetcher = fetcher or PoliteFetcher()
    stats = stats or RunStats()
    scoring = scoring or load_scoring()
    exclude = exclude or ExcludeList()
    target_titles = list(getattr(profile, "target_titles", []) or [])
    weights = dict(getattr(profile, "weights", {}) or {})
    city, state = parse_location(location)
    with session_factory() as session:
        run = Run(niche=niche, location=location, source=source.name, verifier=verifier.name, limit=limit,
                  profile=getattr(profile, "name", None), dry_run=False)
        session.add(run)
        session.commit()
        stats.run_id = run.id
        if budget:
            budget.run_id = run.id

        progress(f"[{source.name}] '{niche}' / '{location}' araniyor (limit {limit})...")
        fetch_n = limit * 2 if source.name == "osm" else limit + 10  # tekrarlar/elemeler icin pay (Places: kredi)
        key = Cache.search_key(source.name, niche, location, fetch_n, hints, grid)
        found = cache.get_search(key, source.name) if cache else None
        stats.from_cache_search = found is not None
        if found is None:
            found = source.search(niche, location, fetch_n, hints=hints)
            if cache:
                cache.put_search(key, source.name, found)
        else:
            progress("  arama sonucu onbellekten (istek/kota harcanmadi)")
        stats.warnings += source.warnings
        stats.found = len(found)

        ctx = Ctx(session, run, fetcher, EmailFinder(verifier), verifier, budget, cache, exclude, ChainDetector(),
                  registry, scoring, stats, include_chains, target_titles, weights, state=state, city=city, llm=llm)
        fresh: list[SrcCompany] = []
        seen_domains: set[str] = set()
        known = {c.domain: c for c in session.scalars(select(Company))}
        for c in found:
            if not c.domain or c.domain in seen_domains:
                continue
            seen_domains.add(c.domain)
            if exclude.blocks_domain(c.domain):
                stats.excluded += 1
            elif c.domain in known:
                stats.duplicates += 1
                stats.merged += merge_known(session, known[c.domain], c, run)
            else:
                fresh.append(c)
        fresh = fresh[:limit]  # asla limitin ustune cikma
        progress(f"{stats.found} firma bulundu | tekrar {stats.duplicates} (birlestirilen {stats.merged}) | "
                 f"exclude {stats.excluded} | islenecek {len(fresh)}.")

        if stats.from_cache_search:
            src_cost = 0.0
        else:
            src_cost = budget.run_usd[source.name] if budget else source.cost_usd
        places_share = src_cost / len(fresh) if fresh else 0.0
        for i, c in enumerate(fresh, 1):
            try:
                v = ctx.chains.check_known(c.name, c.domain, c.brand)
                if v.is_chain and not include_chains:
                    ctx.ephemeral[c.domain] = {}
                    _save_chain_stub(ctx, c, v.reason)
                    progress(f"  {i}/{len(fresh)} {c.domain} ZINCIR ({v.reason}) -> atlandi")
                    continue
                process_company(ctx, c, places_share, v.reason if v.is_chain else "")
                progress(f"  {i}/{len(fresh)} {c.domain}")
            except Exception as exc:  # tek firma tum calismayi durdurmasin
                session.rollback()
                stats.errors += 1
                log.exception("Firma islenemedi: %s", c.domain)
                progress(f"  {i}/{len(fresh)} {c.domain} HATA: {exc}")
        stats.robots_blocked = fetcher.blocked_by_robots
        stats.llm_line = llm.summary() if llm else ""
        stats.cache_hits = dict(cache.hits) if cache else {}
        if budget:
            stats.usage_lines = budget.summary_lines()
            stats.warnings += budget.warnings

        rows = build_rows(
            session, run.id, statuses, include_chains=include_chains,
            min_score=getattr(profile, "min_score", 0) or 0, min_rating=getattr(profile, "min_rating", None),
            min_reviews=getattr(profile, "min_reviews", None),
            require_decision_maker=getattr(profile, "require_decision_maker", False), ephemeral=ctx.ephemeral)
        stats.csv_rows = len(rows)
        run.finished_at = datetime.now(timezone.utc)
        run.found, run.processed, run.emails_count = stats.found, stats.processed, len(rows)
        run.usage_json = json.dumps(dict(budget.service_used)) if budget else "{}"
        run.cost_usd = stats.total_cost
        session.commit()
        if out_path:
            stats.csv_path = str(write_csv(rows, out_path))
        if xlsx_path:
            stats.xlsx_path = str(write_xlsx(rows, xlsx_path, {
                "niche": niche, "location": location, "source": source.name, "verifier": verifier.name,
                "profile": getattr(profile, "name", "-"), "chains_included": include_chains}))
    return stats


def estimate_run(limit: int, source_name: str, verifier_name: str, budget: Budget, grid: int = 1) -> dict:
    """--dry-run: ag istegi atmadan tahmini istek/kredi ve maliyet."""
    from sources.google_places import SERVICE, estimate_requests
    est: dict = {"lines": [], "warnings": []}
    if source_name == "google_places":
        want = estimate_requests(limit + 10, grid)
        allowed = budget.remaining(SERVICE, "places")
        used = min(want, allowed)
        monthly_left = budget.monthly_limits.get(SERVICE, 10**9) - budget.month_used(SERVICE)
        free_left = max(0, budget.free_quota.get(SERVICE, 0) - budget.month_used(SERVICE))
        cost = max(0, used - free_left) * budget.unit_price.get(SERVICE, 0)
        est["lines"].append(f"Places istegi: ~{want} gerekir, bu calismada en fazla {used} atilir "
                            f"(limit: calisma {budget.run_limits['places']}, ay kalan {monthly_left}); tahmini maliyet ${cost:.2f}")
        if want > allowed:
            est["warnings"].append(f"Places: {want} istek gerekirken yalnizca {allowed} izinli; sonuc kisitli olacak")
        est["places_requests"], est["places_cost"] = used, cost
    else:
        est["lines"].append("OSM: ~2-3 ucretsiz istek (Nominatim + Overpass); Places/kredi harcanmaz")
    est["lines"].append(f"Site tarama: ~{limit} firma x en fazla 6 sayfa = <= {limit * 6} HTTP istegi "
                        f"(host basina {config.CRAWL_DELAY_SECONDS}s bekleme; ~{math.ceil(limit * 6 * config.CRAWL_DELAY_SECONDS / 60)} dk)")
    if verifier_name in ("none", "free"):
        est["lines"].append(f"Dogrulama: '{verifier_name}' -> kredi harcanmaz")
    else:
        want_v = math.ceil(limit * 1.5)
        allowed_v = budget.remaining(verifier_name, "verify")
        est["lines"].append(f"Dogrulama ({verifier_name}): ~{want_v} kredi gerekir, en fazla {min(want_v, allowed_v)} harcanir "
                            f"(limit: calisma {budget.run_limits['verify']}, kalan {allowed_v})")
        if want_v > allowed_v:
            est["warnings"].append(f"Dogrulama: ~{want_v} gerekirken {allowed_v} izinli; kalan adresler 'unverified' olur")
    return est


def format_summary(stats: RunStats) -> str:
    n = stats.processed or 1
    avg = sum(stats.scores) / len(stats.scores) if stats.scores else 0
    lines = [
        f"Calisma #{stats.run_id}",
        f"  Bulunan firma: {stats.found} | tekrar: {stats.duplicates} (kaynagi birlestirilen: {stats.merged}) | "
        f"exclude: {stats.excluded} | zincir: {stats.chains} | islenen: {stats.processed} | hata: {stats.errors}",
        f"  Site acilan: {stats.crawl_ok} | robots.txt engeli: {stats.robots_blocked}"
        + (f" | acilamama nedenleri: {dict(stats.crawl_fail.most_common())}" if stats.crawl_fail else ""),
        f"  Isim bulunan: {stats.names_found} ({stats.names_found / n:.0%}) | karar verici 'yes': {stats.decision_makers_yes}",
        f"  E-postasi olan firma: {stats.with_email} ({stats.with_email / n:.0%})",
        f"  E-postalar durum: {dict(stats.emails_by_status)} | kaynak: {dict(stats.emails_by_source)}",
        f"  Skor: ort {avg:.1f}, en yuksek {max(stats.scores, default=0):.0f}, >=50: {sum(s >= 50 for s in stats.scores)} | "
        f"sinyaller: {dict(stats.signal_counts.most_common())}",
        f"  Maliyet: toplam ${stats.total_cost:.4f} (places ${stats.cost_places:.4f}, dogrulama ${stats.cost_verify:.4f}, LLM ${stats.cost_llm:.4f})",
        f"  CSV satiri: {stats.csv_rows} | lead basi maliyet: ${stats.cost_per_lead:.4f}",
    ]
    if stats.llm_line:
        lines.append(f"  {stats.llm_line}")
    if stats.cache_hits:
        lines.append(f"  Onbellek isabeti: {stats.cache_hits}")
    for u in stats.usage_lines:
        lines.append(f"  Kullanim: {u}")
    for w in dict.fromkeys(stats.warnings):
        lines.append(f"  UYARI: {w}")
    lines.append(f"  CSV: {stats.csv_path or '-'} | Excel: {stats.xlsx_path or '-'}")
    return "\n".join(lines)
