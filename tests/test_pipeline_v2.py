import csv

import pytest
import responses
from openpyxl import load_workbook

from crawler.fetcher import PoliteFetcher
from email_finder.verifier import NoVerifier, VerifyResult
from filters.chains import ChainDetector
from filters.exclude import ExcludeList
from icp_profile import ProfileError, load_profile
from pipeline import estimate_run, format_summary, run_pipeline
from signals.registry.base import RegistryRecord, RegistrySource
from sources.base import Company, LeadSource
from storage.cache import Cache
from storage.db import make_session_factory
from storage.history import format_history, list_runs
from storage.models import Company as DbCompany, CompanySource, SiteCache
from storage.usage import Budget
from datetime import date


class FakeSource(LeadSource):
    name = "fake"

    def __init__(self, companies, name="fake"):
        super().__init__()
        self.companies, self.name, self.calls = companies, name, 0

    def is_available(self): return True

    def search(self, niche, location, limit, hints=None):
        self.calls += 1
        return self.companies[:limit]


class MxVerifier:
    name, cost_per_check = "free", 0.0
    def checks_mailbox(self): return False
    def verify(self, email): return VerifyResult("mx_ok")


def page(body, extra=""):
    return f"<html><head><meta name='viewport' content='x'>{extra}</head><body>{body}</body></html>"


def mock_site(domain, body, status=200, extra_paths=()):
    responses.add(responses.GET, f"https://{domain}/robots.txt", status=404)
    if status == 200:
        responses.add(responses.GET, f"https://{domain}", body=page(body), content_type="text/html")
    else:
        responses.add(responses.GET, f"https://{domain}", status=status)
    for p in ("contact", "about", "team", *extra_paths):
        responses.add(responses.GET, f"https://{domain}/{p}", status=404)


def run(comps, sf, **kw):
    return run_pipeline("n", "Denver, CO", kw.pop("limit", 10), kw.pop("source", FakeSource(comps)), MxVerifier(), sf,
                        PoliteFetcher(delay=0), progress=lambda *_: None, **kw)


@responses.activate
def test_exclude_chain_scoring_sorted_csv_xlsx(tmp_path):
    mock_site("good.com", "Jane Roe, Owner <a href='mailto:info@good.com'>m</a> © 2018 Good Inc")
    mock_site("blocked.com", "Bob Lee, Owner bob@blocked.com")
    mock_site("franchise.com", "Own a franchise today <a href='/franchise'>f</a> info@franchise.com")
    mock_site("plain.com", "Hello info@plain.com")
    comps = [Company("Good Co", "https://good.com", source="fake"),
             Company("Blocked", "https://blocked.com", source="fake"),
             Company("Servpro of Denver", "https://servpro-denver.com", source="fake"),  # bilinen marka: taranmaz
             Company("Franchise Co", "https://franchise.com", source="fake"),
             Company("Plain", "https://plain.com", source="fake")]
    sf = make_session_factory("sqlite://")
    ex = ExcludeList(emails={"bob@blocked.com"}, domains={"blocked.com"})
    out, xl = tmp_path / "o.csv", tmp_path / "o.xlsx"
    stats = run(comps, sf, exclude=ex, out_path=str(out), xlsx_path=str(xl))
    assert stats.excluded == 1 and stats.chains == 2 and stats.processed == 3  # good + plain + franchise(site ile zincir)
    rows = list(csv.DictReader(open(out, encoding="utf-8-sig")))
    doms = [r["domain"] for r in rows]
    assert "blocked.com" not in doms and "franchise.com" not in doms and "servpro-denver.com" not in doms
    assert doms[0] == "good.com"  # skora gore sirali
    assert float(rows[0]["score"]) > float(rows[-1]["score"]) and rows[0]["top_signal"]
    assert "stale_site" in rows[0]["signals"] and "website not updated since 2018" in rows[0]["score_reasons"]
    wb = load_workbook(xl)
    ws = wb["Leads"]
    assert ws.freeze_panes == "B2" and ws.auto_filter.ref.startswith("A1:") and ws["A1"].value == "email"
    assert ws.max_row == len(rows) + 1
    # --include-chains: franchise dahil
    sf2 = make_session_factory("sqlite://")
    stats2 = run(comps, sf2, exclude=ex, include_chains=True, out_path=str(tmp_path / "c.csv"))
    rows2 = list(csv.DictReader(open(tmp_path / "c.csv", encoding="utf-8-sig")))
    assert "franchise.com" in [r["domain"] for r in rows2] and any(r["is_chain"] == "yes" for r in rows2)


@responses.activate
def test_blocked_emails_not_verified_and_budget_wiring():
    mock_site("a.com", "Jane Roe, Owner info@a.com")
    calls = []

    class V(MxVerifier):
        def verify(self, e):
            calls.append(e)
            return VerifyResult("mx_ok")
    sf = make_session_factory("sqlite://")
    run_pipeline("n", "Denver, CO", 5, FakeSource([Company("A", "https://a.com", source="fake")]), V(), sf,
                 PoliteFetcher(delay=0), progress=lambda *_: None,
                 exclude=ExcludeList(emails={"jane.roe@a.com"}))
    assert "jane.roe@a.com" not in calls and "info@a.com" in calls


@responses.activate
def test_merge_sources_and_dedup():
    mock_site("a.com", "Jane Roe, Owner")
    sf = make_session_factory("sqlite://")
    run([Company("A", "https://a.com", source="osm", source_id="node/1", phone="555")], sf)
    st = run([Company("A Inc", "https://www.a.com", source="google_places", source_id="pid9", restricted=True,
                      rating=4.0, phone="999")], sf)
    assert st.duplicates == 1 and st.merged == 1 and st.processed == 0
    with sf() as s:
        c = s.query(DbCompany).one()
        assert {(x.source, x.source_id) for x in s.query(CompanySource)} == {("osm", "node/1"), ("google_places", "pid9")}
        assert c.phone == "555" and c.rating is None  # Places alanlari yazilmaz/ezilmez
    st3 = run([Company("A Inc", "https://www.a.com", source="google_places", source_id="pid9", restricted=True)], sf)
    assert st3.merged == 0  # ayni kaynak kaydi tekrar eklenmez


@responses.activate
def test_site_cache_and_search_cache_and_places_privacy():
    mock_site("a.com", "Jane Roe, Owner info@a.com")
    sf = make_session_factory("sqlite://")
    cache = Cache(sf, site_ttl_days=30, places_ttl_days=7)
    src = FakeSource([Company("Google Name", "https://a.com", phone="999", address="G", rating=4.9, review_count=5,
                              source="google_places", source_id="pid", restricted=True)], name="google_places")
    run([], sf, source=src, cache=cache)
    assert src.calls == 1
    n_http = len(responses.calls)
    # ayni arama: Places cagrisi yok (onbellek); DB'de var -> tekrar
    st = run([], sf, source=src, cache=cache)
    assert src.calls == 1 and st.from_cache_search and len(responses.calls) == n_http
    with sf() as s:
        from storage.models import SearchCache
        payload = s.get(SearchCache, Cache.search_key("google_places", "n", "Denver, CO", 20, None, 1)).payload
        assert "pid" in payload and "999" not in payload and "4.9" not in payload and "Google Name" not in payload
        assert s.get(SiteCache, "a.com") is not None
        assert s.query(DbCompany).one().rating is None
    # site onbellegi: farkli DB kaydi olmadan ayni domain yeniden taranmaz
    sf2 = make_session_factory("sqlite://")
    c2 = Cache(sf2)
    c2.put_site("a.com", Cache(sf).get_site("a.com"))
    before = len(responses.calls)
    run([Company("A", "https://a.com", source="osm")], sf2, cache=c2)
    assert len(responses.calls) == before and c2.hits["site"] >= 1


@responses.activate
def test_places_ephemeral_rating_in_output_and_signals(tmp_path):
    mock_site("a.com", "Jane Roe, Owner info@a.com")
    sf = make_session_factory("sqlite://")
    c = Company("G", "https://a.com", rating=3.8, review_count=4, source="google_places", source_id="p", restricted=True)
    run([c], sf, out_path=str(tmp_path / "x.csv"))
    r = list(csv.DictReader(open(tmp_path / "x.csv", encoding="utf-8-sig")))[0]
    assert r["rating"] == "3.8" and r["review_count"] == "4"  # bu calismanin ciktisinda var
    assert "low_reviews" in r["signals"] and "low_rating" in r["signals"]
    with sf() as s:
        assert s.query(DbCompany).one().rating is None  # DB'de yok


class FakeRegistry(RegistrySource):
    state = "CO"
    def is_available(self): return True
    def lookup(self, name, city=""): return RegistryRecord(name, date.today())


@responses.activate
def test_new_business_signal_via_registry_with_cache():
    mock_site("a.com", "Jane Roe, Owner info@a.com")
    sf = make_session_factory("sqlite://")
    st = run([Company("Fresh LLC", "https://a.com", source="fake")], sf, registry=FakeRegistry(), cache=Cache(sf))
    assert st.signal_counts["new_business"] == 1


def test_profile_loading_and_errors(tmp_path):
    p = tmp_path / "x.yaml"
    p.write_text("niche: law firm\nlocations: ['Denver, CO']\nlimit: 5\nfilters:\n  min_rating: 4\n  exclude_chains: false\n", encoding="utf-8")
    pr = load_profile(str(p))
    assert pr.niche == "law firm" and pr.limit == 5 and pr.min_rating == 4 and pr.exclude_chains is False
    bad = tmp_path / "bad.yaml"
    bad.write_text("niche: x\nlocations: [a]\nbogus: 1\n", encoding="utf-8")
    with pytest.raises(ProfileError):
        load_profile(str(bad))
    with pytest.raises(ProfileError):
        load_profile("nope_profile")
    assert load_profile("phoenix_cleaning").hints["keywords"]


@responses.activate
def test_history_and_summary():
    mock_site("a.com", "Jane Roe, Owner")
    sf = make_session_factory("sqlite://")
    b = Budget(sf)
    st = run([Company("A", "https://a.com", source="fake")], sf, budget=b)
    with sf() as s:
        text = format_history(list_runs(s))
    assert "n / Denver, CO" in text and "fake" in text
    assert "Skor:" in format_summary(st)


def test_estimate_run_warns_when_limits_too_small(monkeypatch):
    b = Budget(None, run_limits={"places": 2, "verify": 5}, monthly_limits={"google_places": 1000, "reoon": 600})
    est = estimate_run(100, "google_places", "reoon", b)
    assert est["places_requests"] == 2 and any("Places" in w for w in est["warnings"]) and any("Dogrulama" in w for w in est["warnings"])
    assert not estimate_run(10, "osm", "none", b)["warnings"]


def test_chain_detector_known_and_repeat():
    d = ChainDetector(["molly maid", "morgan & morgan"])
    assert d.check_known("Molly Maid of Phoenix", "x.com").is_chain
    assert not d.check_known("Acme Cleaning", "acme.com").is_chain
    assert d.check_known("X", "x.com", brand="Foo").is_chain
