import json
from datetime import date

import pytest
import responses

from crawler.site import Page, SiteData
from signals.engine import compute_signals
from signals.paid import PAID_SIGNALS
from signals.registry import ColoradoRegistry, get_registry
from signals.registry.base import RegistryRecord, norm_entity
from signals.scoring import load_scoring, score_company


def site(feat_home=None, extra=None, https=True):
    base = {"booking": False, "chat_widget": False, "contact_form": False, "viewport": True, "copyright_year": None}
    pages = [Page("https://a.com", "home", "", features={**base, **(feat_home or {})})]
    pages += extra or []
    return SiteData("https://a.com", pages=pages, ok=True, https=https)


def names(hits):
    return {h.name for h in hits}


def test_site_signals_all_missing():
    hits = compute_signals(site({"viewport": False, "copyright_year": 2019}, https=False), now_year=2026)
    assert names(hits) == {"no_online_booking", "no_live_chat", "no_contact_form", "not_mobile_friendly", "no_ssl", "stale_site"}
    assert [h.detail for h in hits if h.name == "stale_site"] == [{"year": 2019}]


def test_site_signals_all_present_yields_none():
    s = site({"booking": True, "chat_widget": True, "contact_form": True, "copyright_year": 2026})
    assert compute_signals(s, now_year=2026) == []


def test_hiring_signal_and_no_openings():
    careers = Page("https://a.com/careers", "careers", "", features={"hiring_text": True})
    assert "hiring_open_positions" in names(compute_signals(site(extra=[careers])))
    none = Page("https://a.com/careers", "careers", "", features={"hiring_text": True, "no_openings_text": True})
    assert "hiring_open_positions" not in names(compute_signals(site(extra=[none])))


def test_google_and_registry_signals_and_failed_site():
    hits = compute_signals(None, rating=3.9, review_count=7, registry_months_ago=10)
    assert names(hits) == {"low_reviews", "low_rating", "new_business"}
    assert "new_business" not in names(compute_signals(None, registry_months_ago=40))
    assert compute_signals(SiteData("x", ok=False)) == []  # site acilmadiysa site sinyali uretme


def test_scoring_weights_clamp_top_signal_and_languages():
    cfg = load_scoring()
    hits = compute_signals(site({"copyright_year": 2019}, extra=[Page("u", "careers", "", features={"hiring_text": True})]),
                           rating=3.5, review_count=3, registry_months_ago=5, now_year=2026)
    r = score_company(hits, "yes", ["valid"], cfg, lang="en")
    assert 0 < r.score <= 100 and r.top_signal == "has open job listings (careers page / hiring banner)"
    assert r.reasons_text.startswith("+16") and "decision maker found (yes)" in r.reasons_text
    tr = score_company(hits, "yes", ["valid"], cfg, lang="tr")
    assert tr.top_signal == "kariyer sayfasında açık ilan var"
    # agirlik ezme: profil hiring agirligini 0 yapinca top_signal degisir
    r2 = score_company(hits, "no", [], cfg, weight_overrides={"hiring_open_positions": 0}, lang="en")
    assert r2.top_signal != r.top_signal and "decision maker" not in r2.reasons_text
    stale = [p for _, _, p in r.hits if "updated since" in p]
    assert stale == ["website not updated since 2019"]
    big = score_company(hits, "yes", ["valid"], cfg, weight_overrides={"no_ssl": 500, "no_live_chat": 500})
    assert big.score == 100.0  # 100e sinirlanir


def test_score_zero_when_nothing():
    r = score_company([], "no", [], load_scoring())
    assert r.score == 0 and r.top_signal == "" and r.reasons == []


def test_scoring_yaml_is_consistent():
    cfg = load_scoring()
    for name, s in cfg["signals"].items():
        assert s["weight"] > 0 and s["en"] and s["tr"], name


@responses.activate
def test_colorado_registry_lookup():
    from signals.registry.colorado import URL
    responses.add(responses.GET, URL, json=[
        {"entityname": "Acme Cleaning Services Inc", "entityformdate": "2026-03-10T00:00:00.000",
         "entitystatus": "Good Standing", "entitytype": "DPC", "principalcity": "Denver"},
        {"entityname": "ACME CLEANING SERVICES LLC", "entityformdate": "2020-01-01T00:00:00.000",
         "entitystatus": "Good Standing", "principalcity": "Denver"}])
    reg = ColoradoRegistry(gap=0)
    rec = reg.lookup("Acme Cleaning Services, LLC", "Denver")
    assert rec and rec.formed == date(2026, 3, 10) and rec.months_ago(date(2026, 12, 6)) == 9
    assert "upper(entityname) like '%ACME CLEANING SERVICES%'" in responses.calls[0].request.params["$where"]
    assert reg.lookup("ab") is None  # cok kisa isim sorgulanmaz
    assert norm_entity("Foo Bar LLC, Delinquent January 1, 2006") == "foo bar"


def test_other_state_registries_are_disabled_stubs():
    assert get_registry("AZ") is None and get_registry("UT") is None and get_registry("ZZ") is None
    assert get_registry("CO") is not None and get_registry("TX") is not None


@responses.activate
def test_texas_registry_lookup():
    from signals.registry.texas import URL, TexasRegistry
    responses.add(responses.GET, URL, json=[
        {"taxpayer_name": "ACME CLEANING LLC", "taxpayer_city": "DALLAS", "sos_status_code": "A",
         "sos_charter_date": "2019-02-01T00:00:00.000"},
        {"taxpayer_name": "ACME CLEANING, INC.", "taxpayer_city": "AUSTIN", "sos_status_code": "A",
         "responsibility_beginning_date": "2026-05-04T00:00:00.000"},
        {"taxpayer_name": "ACME CLEANING SUPPLY LLC", "taxpayer_city": "AUSTIN", "sos_status_code": "A",
         "sos_charter_date": "2026-11-01T00:00:00.000"}])
    reg = TexasRegistry(gap=0)
    rec = reg.lookup("Acme Cleaning", "Austin")
    assert rec and rec.formed == date(2026, 5, 4) and rec.city == "Austin"  # sehir eslesmesi, yedek tarih
    assert "upper(taxpayer_name) like '%ACME CLEANING%'" in responses.calls[0].request.params["$where"]
    assert reg.lookup("Acme Cleaning", "Houston").formed == date(2019, 2, 1)  # sehir yoksa ilk tam eslesme


def test_paid_signals_disabled():
    for cls in PAID_SIGNALS:
        sig = cls()
        assert not sig.enabled and not sig.is_available()
        with pytest.raises(NotImplementedError):
            sig.collect("x", "x.com")
