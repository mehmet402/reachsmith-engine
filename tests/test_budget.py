from datetime import datetime, timedelta, timezone

import pytest
import responses

from email_finder.finder import EmailFinder
from email_finder.verifier import MeteredVerifier, NoVerifier, Reoon, get_verifier
from extract.decision_maker import DecisionMaker
from storage.db import make_session_factory
from storage.usage import Budget

DM = DecisionMaker("Jane", "Roe", "Owner", "yes", "r")
REOON = "https://emailverifier.reoon.com/api/v1/verify"


def test_budget_run_limit_and_free_quota_cost():
    b = Budget(None, run_limits={"places": 3}, monthly_limits={"google_places": 100},
               free_quota={"google_places": 2}, unit_price={"google_places": 0.035})
    assert [b.consume("google_places", "places") for _ in range(4)] == [True, True, True, False]
    assert b.run_usd["google_places"] == pytest.approx(0.035)  # ilk 2 ucretsiz, 3. ucretli
    assert b.denied["places"] == 1 and any("limit doldu" in w for w in b.warnings)


def test_budget_monthly_and_daily_persist_in_sqlite():
    sf = make_session_factory("sqlite://")
    now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    b1 = Budget(sf, run_limits={"verify": 100}, monthly_limits={"reoon": 5}, daily_limits={"reoon": 3}, now=lambda: now)
    assert all(b1.consume("reoon", "verify") for _ in range(3))
    assert not b1.consume("reoon", "verify")  # gunluk 3 doldu
    b2 = Budget(sf, run_limits={"verify": 100}, monthly_limits={"reoon": 5}, daily_limits={"reoon": 3},
                now=lambda: now + timedelta(days=1))  # yeni calisma, ertesi gun
    assert b2.day_used("reoon") == 0 and b2.month_used("reoon") == 3
    assert b2.consume("reoon", "verify") and b2.consume("reoon", "verify") and not b2.consume("reoon", "verify")  # ay: 5
    b3 = Budget(sf, run_limits={"verify": 100}, monthly_limits={"reoon": 5}, now=lambda: now + timedelta(days=40))
    assert b3.month_used("reoon") == 0  # yeni ay


def test_budget_warns_near_quota_and_refund():
    b = Budget(None, run_limits={"verify": 100}, monthly_limits={"reoon": 10}, warn_ratio=0.8)
    for _ in range(8):
        b.consume("reoon", "verify")
    assert any("%80" in w for w in b.warnings)
    b.refund("reoon", "verify")
    assert b.month_used("reoon") == 7


@responses.activate
def test_reoon_real_shapes_and_metering():
    responses.add(responses.GET, REOON, json={"status": "safe", "is_catch_all": False})
    responses.add(responses.GET, REOON, json={"status": "catch_all"})
    responses.add(responses.GET, REOON, json={"status": "unknown"})
    responses.add(responses.GET, REOON, json={"status": "invalid"})
    b = Budget(None, run_limits={"verify": 3}, monthly_limits={"reoon": 100})
    v = MeteredVerifier(Reoon(api_key="k", mode="power"), b)
    assert [v.verify("a@x.com").status, v.verify("b@x.com").status] == ["valid", "catch_all"]
    assert v.verify("c@x.com").status == "unverified" and b.month_used("reoon") == 2  # unknown iade
    assert v.verify("d@x.com").status == "invalid"
    assert v.verify("e@x.com").status == "unverified"  # run limiti (3) doldu: istek atilmadi
    assert len(responses.calls) == 4
    q = responses.calls[0].request.url
    assert "mode=power" in q and "key=k" in q


@responses.activate
def test_reoon_credit_exhausted_marks_rest_unverified():
    responses.add(responses.GET, REOON, status=429, body="limit")
    b = Budget(None, run_limits={"verify": 10}, monthly_limits={"reoon": 100})
    v = MeteredVerifier(Reoon(api_key="k"), b)
    assert v.verify("a@x.com").status == "unverified" and v.exhausted
    assert v.verify("b@x.com").status == "unverified" and len(responses.calls) == 1


def test_get_verifier_none_and_reoon_key(monkeypatch):
    import config
    assert isinstance(get_verifier("none"), NoVerifier)
    monkeypatch.setattr(config, "REOON_API_KEY", "k")
    assert get_verifier("auto", Budget(None)).name == "reoon"
    assert NoVerifier().verify("a@b.com").status == "unverified"


class Limited:
    """Ilk N cagrida valid, sonra unverified."""
    name, cost_per_check = "reoon", 0.0
    def __init__(self, ok): self.ok, self.calls = ok, 0
    def checks_mailbox(self): return True
    def verify(self, email):
        from email_finder.verifier import VerifyResult
        self.calls += 1
        return VerifyResult("unverified", "limit") if self.calls > self.ok else VerifyResult("invalid")


def test_finder_limit_hit_marks_single_guess_unverified():
    v = Limited(ok=1)
    leads = EmailFinder(v).find({}, "x.com", DM)  # 1. kalip invalid, 2. cagri limit -> tek tahmin unverified
    assert len(leads) == 1 and leads[0].status == "unverified" and leads[0].source == "pattern"
    assert v.calls == 2


def test_finder_none_verifier_exports_site_emails_and_one_guess():
    leads = EmailFinder(NoVerifier()).find({"info@x.com": "u"}, "x.com", DM)
    assert {(l.email, l.status) for l in leads} == {("info@x.com", "unverified"), ("jane.roe@x.com", "unverified")}
