import csv

import responses

import config
from crawler.fetcher import PoliteFetcher
from email_finder.verifier import VerifyResult
from pipeline import run_pipeline
from sources.base import Company, LeadSource
from storage.db import make_session_factory
from storage.models import Company as DbCompany


class FakeSource(LeadSource):
    name = "fake"

    def __init__(self, companies, cost=0.0):
        super().__init__()
        self.companies, self.cost_usd = companies, cost

    def is_available(self): return True
    def search(self, niche, location, limit, hints=None): return self.companies[:limit]


class FakeVerifier:
    name, cost_per_check = "fake", 0.001
    def checks_mailbox(self): return False
    def verify(self, email): return VerifyResult("mx_ok" if email.endswith("@a.com") else "invalid")


PAGE = "<html><body><h1>Team</h1><p>Jane Roe, Owner</p><a href='mailto:info@a.com'>x</a></body></html>"


@responses.activate
def test_pipeline_end_to_end_dedup_and_limit(tmp_path):
    responses.add(responses.GET, "https://a.com/robots.txt", status=404)
    responses.add(responses.GET, "https://a.com", body=PAGE, content_type="text/html")
    for p in ("contact", "about", "team"):
        responses.add(responses.GET, f"https://a.com/{p}", status=404)
    responses.add(responses.GET, "https://b.com/robots.txt", status=404)
    responses.add(responses.GET, "https://b.com", status=500)
    comps = [Company("A Co", "https://a.com", rating=4.0, source="fake", restricted=False),
             Company("A dup", "https://www.a.com", source="fake"),
             Company("B Co", "https://b.com", source="fake"),
             Company("C Co", "https://c.com", source="fake")]
    sf = make_session_factory("sqlite://")
    out = tmp_path / "x.csv"
    stats = run_pipeline("n", "Phoenix, AZ", 2, FakeSource(comps, cost=0.07), FakeVerifier(), sf,
                         PoliteFetcher(delay=0), str(out), progress=lambda *_: None)
    assert stats.processed == 2 and stats.found == 4  # limit asilmadi (a.com, b.com)
    assert stats.names_found == 1 and stats.with_email == 1 and stats.crawl_ok == 1
    rows = list(csv.DictReader(open(out, encoding="utf-8-sig")))
    emails = {r["email"]: r for r in rows}
    assert set(emails) == {"jane.roe@a.com", "info@a.com"}
    assert emails["jane.roe@a.com"]["first_name"] == "Jane" and emails["jane.roe@a.com"]["email_source"] == "pattern"
    assert float(emails["info@a.com"]["cost_usd"]) > 0 and stats.cost_places == 0.07

    # ikinci calisma: ayni domainler DB'de -> tekrar sayilir, yeniden islenmez
    stats2 = run_pipeline("n", "Phoenix, AZ", 2, FakeSource(comps), FakeVerifier(), sf,
                          PoliteFetcher(delay=0), progress=lambda *_: None)
    assert stats2.duplicates >= 2 and stats2.processed <= 1


@responses.activate
def test_restricted_places_fields_not_persisted():
    responses.add(responses.GET, "https://g.com/robots.txt", status=404)
    responses.add(responses.GET, "https://g.com", content_type="text/html",
                  body='<script type="application/ld+json">{"@type":"LocalBusiness","name":"Site Name","telephone":"555"}</script>')
    for p in ("contact", "about", "team"):
        responses.add(responses.GET, f"https://g.com/{p}", status=404)
    c = Company("Google Name", "https://g.com", phone="999", address="G addr", rating=4.9, review_count=50,
                source="google_places", source_id="pid", restricted=True)
    sf = make_session_factory("sqlite://")
    run_pipeline("n", "Denver, CO", 1, FakeSource([c]), FakeVerifier(), sf, PoliteFetcher(delay=0), progress=lambda *_: None)
    with sf() as s:
        row = s.query(DbCompany).one()
        assert (row.name, row.phone, row.address, row.rating, row.review_count, row.source_id) == \
               ("Site Name", "555", "", None, None, "pid")


@responses.activate
def test_llm_only_when_rules_find_no_name(tmp_path):
    from tests.test_llm import client
    from extract.llm import HaikuExtractor
    nameless = "<html><body><h1>About</h1><p>" + "We clean offices across Phoenix. " * 20 + \
               "Questions? Ask Maria Lopez for a quote.</p><a href='mailto:info@d.com'>x</a></body></html>"
    for dom, body in (("a.com", PAGE), ("d.com", nameless)):
        responses.add(responses.GET, f"https://{dom}/robots.txt", status=404)
        responses.add(responses.GET, f"https://{dom}", body=body, content_type="text/html")
        for p in ("contact", "about", "team"):
            responses.add(responses.GET, f"https://{dom}/{p}", status=404)
    c = client({"first_name": "Maria", "last_name": "Lopez", "title": "Founder", "icp_fit": "yes", "reason": "founder"})
    llm = HaikuExtractor(enabled=True, client=c)
    comps = [Company("A Co", "https://a.com", source="fake"), Company("D Co", "https://d.com", source="fake")]
    stats = run_pipeline("n", "Phoenix, AZ", 2, FakeSource(comps), FakeVerifier(), make_session_factory("sqlite://"),
                         PoliteFetcher(delay=0), str(tmp_path / "o.csv"), progress=lambda *_: None, llm=llm)
    assert llm.calls == 1  # a.com'da kural tabanli isim buldu, LLM cagrilmadi
    assert stats.cost_llm > 0 and stats.names_found == 2 and "Haiku: 1 istek" in stats.llm_line
