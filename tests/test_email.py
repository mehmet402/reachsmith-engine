import dns.resolver
import pytest
import responses

import config
from email_finder.finder import EmailFinder, infer_pattern
from email_finder.patterns import generate_candidates, is_role_address
from email_finder.verifier import (FreeVerifier, MillionVerifier, Reoon, VerifyResult, ZeroBounce, get_verifier)
from extract.decision_maker import DecisionMaker


class FakeResolver:
    def __init__(self, table):
        self.table, self.lifetime, self.calls = table, 0, 0

    def resolve(self, domain, rtype):
        self.calls += 1
        r = self.table.get(domain)
        if r is None:
            raise dns.resolver.NXDOMAIN()
        return r


class MX:
    def __init__(self, h): self.exchange = h
    # str(exchange) bos ise null MX


def test_patterns_and_roles():
    c = dict(generate_candidates("Jane", "O'Roe", "x.com"))
    assert c["jane.oroe@x.com"] == "first.last" and c["joroe@x.com"] == "flast" and c["janeo@x.com"] == "firstl"
    assert generate_candidates("Jane", "", "x.com") == [("jane@x.com", "first")]
    assert is_role_address("info@x.com") and is_role_address("sales2@x.com") and not is_role_address("jane@x.com")


def test_free_verifier_syntax_mx_cache():
    fr = FakeResolver({"good.com": [MX("mail.good.com.")], "nullmx.com": [MX(".")]})
    v = FreeVerifier(resolver=fr)
    assert v.verify("a@good.com").status == "mx_ok"
    assert v.verify("b@good.com").status == "mx_ok" and fr.calls == 1
    assert v.verify("a@nodomain.com").status == "invalid"
    assert v.verify("a@nullmx.com").status == "invalid"
    assert v.verify("not-an-email").status == "invalid"


def test_paid_verifiers_disabled_without_key(monkeypatch):
    for cls in (MillionVerifier, Reoon, ZeroBounce):
        assert not cls(api_key="").is_available()
    for k in ("MILLIONVERIFIER_API_KEY", "REOON_API_KEY", "ZEROBOUNCE_API_KEY"):
        monkeypatch.setattr(config, k, "")
    monkeypatch.setattr(config, "VERIFIER", "auto")
    assert get_verifier().name == "free"
    with pytest.raises(RuntimeError):
        get_verifier("reoon")


@responses.activate
def test_paid_verifier_mapping():
    responses.add(responses.GET, "https://api.millionverifier.com/api/v3/", json={"result": "ok"})
    responses.add(responses.GET, "https://emailverifier.reoon.com/api/v1/verify", json={"status": "catch_all"})
    responses.add(responses.GET, "https://api.zerobounce.net/v2/validate", json={"status": "catch-all"})
    assert MillionVerifier(api_key="k").verify("a@b.com").status == "valid"
    assert Reoon(api_key="k").verify("a@b.com").status == "catch_all"
    assert ZeroBounce(api_key="k").verify("a@b.com").status == "catch_all"


class StubVerifier:
    def __init__(self, table, mailbox=False):
        self.table, self.mailbox = table, mailbox

    def checks_mailbox(self): return self.mailbox
    def verify(self, email): return VerifyResult(self.table.get(email, "invalid"))


DM = DecisionMaker("Jane", "Roe", "Owner", "yes", "r")


def test_finder_site_emails_and_free_mode_single_guess():
    v = StubVerifier({"info@x.com": "mx_ok", "jane.roe@x.com": "mx_ok"})
    f = EmailFinder(v)
    leads = f.find({"info@x.com": "u", "other@elsewhere.com": "u"}, "x.com", DM)
    assert [(l.email, l.source) for l in leads] == [("jane.roe@x.com", "pattern"), ("info@x.com", "website")]
    assert f.checks == 2  # elsewhere.com elendi


def test_finder_uses_site_pattern_hint_and_skips_when_person_email_found():
    assert infer_pattern(["info@x.com", "bob@x.com"], "x.com") == "first"
    v = StubVerifier({"jane@x.com": "mx_ok", "bob@x.com": "mx_ok"})
    leads = EmailFinder(v).find({"bob@x.com": "u"}, "x.com", DM)
    assert leads[0].email == "jane@x.com" and leads[0].pattern == "first"
    v2 = StubVerifier({"jane@x.com": "mx_ok"})
    only = EmailFinder(v2).find({"jane@x.com": "u"}, "x.com", DM)
    assert len(only) == 1 and only[0].for_decision_maker and only[0].source == "website"


def test_finder_paid_mode_stops_at_valid_and_catch_all():
    v = StubVerifier({"jane.roe@x.com": "invalid", "jane@x.com": "valid"}, mailbox=True)
    f = EmailFinder(v)
    leads = f.find({}, "x.com", DM)
    assert [(l.email, l.status) for l in leads] == [("jane@x.com", "valid")] and f.checks == 2
    v = StubVerifier({"jane.roe@x.com": "catch_all"}, mailbox=True)
    assert EmailFinder(v).find({}, "x.com", DM)[0].status == "catch_all"
    assert EmailFinder(StubVerifier({}, mailbox=True)).find({}, "x.com", DM) == []


def test_finder_caps_emails_per_company():
    emails = {f"p{i}@x.com": "u" for i in range(10)}
    v = StubVerifier({e: "mx_ok" for e in emails})
    f = EmailFinder(v, max_per_company=3)
    assert len(f.find(emails, "x.com", None)) == 3 and f.checks == 3  # 3 dogrulanmis adreste durur (kredi tasarrufu)


def test_nickname_email_counts_as_decision_maker_email():
    dm = DecisionMaker("Jeffrey", "Wolf", "Founder", "yes", "r")
    v = StubVerifier({"jeff@x.com": "mx_ok"})
    leads = EmailFinder(v).find({"jeff@x.com": "u"}, "x.com", dm)
    assert len(leads) == 1 and leads[0].email == "jeff@x.com" and leads[0].for_decision_maker
