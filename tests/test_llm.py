"""Haiku karar verici: gercek API istegi yok, istemci sahte."""
import json
from types import SimpleNamespace

from crawler.site import Page, SiteData
from extract.llm import HaikuExtractor, build_page_text

TEAM = "Meet our team\nJane Roe founded Acme Cleaning in 2009 and still runs it day to day.\n" + "Lorem ipsum. " * 30


class FakeMessages:
    def __init__(self, payload, tin=1500, tout=60, stop="end_turn"):
        self.payload, self.tin, self.tout, self.stop = payload, tin, tout, stop
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, usage=SimpleNamespace(input_tokens=self.tin, output_tokens=self.tout),
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


def client(payload, **kw):
    return SimpleNamespace(messages=FakeMessages(payload, **kw))


def site(text=TEAM):
    return SiteData(website="https://acme.com", ok=True, final_url="https://acme.com/",
                    pages=[Page(url="https://acme.com/", kind="home", text="Welcome " * 40),
                           Page(url="https://acme.com/team", kind="team", text=text)])


def test_disabled_by_default_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not HaikuExtractor().enabled
    assert not HaikuExtractor(enabled=True).enabled  # anahtar yoksa acilamaz
    assert HaikuExtractor(enabled=False, client=client({})).enabled is False


def test_extracts_and_prices():
    c = client({"first_name": "Jane", "last_name": "Roe", "title": "Founder", "icp_fit": "yes", "reason": "founded it"})
    ex = HaikuExtractor(enabled=True, client=c)
    dm, usd = ex.extract(site())
    assert dm.first_name == "Jane" and dm.last_name == "Roe" and dm.source == "llm" and dm.icp_fit == "yes"
    assert abs(usd - (1500 / 1e6 * 0.10 + 60 / 1e6 * 0.50)) < 1e-9
    kw = c.messages.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["messages"][0]["content"].index("TEAM PAGE") < kw["messages"][0]["content"].index("HOME PAGE")


def test_rejects_name_not_in_text():
    c = client({"first_name": "John", "last_name": "Smith", "title": "CEO", "icp_fit": "yes", "reason": "x"})
    dm, usd = HaikuExtractor(enabled=True, client=c).extract(site())
    assert dm is None and usd > 0


def test_hard_caps():
    c = client({"first_name": "", "last_name": "", "title": "", "icp_fit": "no", "reason": "none"})
    ex = HaikuExtractor(enabled=True, client=c, max_calls=2)
    for _ in range(5):
        ex.extract(site())
    assert ex.calls == 2 and ex.skipped_budget == 3
    ex2 = HaikuExtractor(enabled=True, client=client({}), max_usd=0.00001)
    assert ex2.extract(site()) == (None, 0.0) and ex2.calls == 0 and not c.messages.calls[2:]


def test_page_text_capped():
    assert len(build_page_text(site("x" * 50000), 1000)) <= 1000 + 10


def test_refusal_and_bad_json():
    dm, _ = HaikuExtractor(enabled=True, client=client({}, stop="refusal")).extract(site())
    assert dm is None
    bad = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        stop_reason="end_turn", usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        content=[SimpleNamespace(type="text", text="not json")])))
    ex = HaikuExtractor(enabled=True, client=bad)
    assert ex.extract(site())[0] is None and ex.errors == 1
