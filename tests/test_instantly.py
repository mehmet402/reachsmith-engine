import json

import pytest
import responses

from filters.exclude import ExcludeList
from integrations.instantly.client import BASE, InstantlyClient, InstantlyError
from integrations.instantly.transfer import plan_transfer, run_transfer, to_lead

ROWS = [
    {"email": "a@x.com", "first_name": "A", "last_name": "B", "company_name": "X", "website": "https://x.com", "domain": "x.com",
     "phone": "1", "score": "40", "top_signal": "no online booking", "email_status": "valid", "is_chain": ""},
    {"email": "b@y.com", "domain": "y.com", "email_status": "mx_ok", "score": "10", "top_signal": "", "is_chain": ""},
    {"email": "c@z.com", "domain": "z.com", "email_status": "unverified", "score": "5", "is_chain": ""},
    {"email": "d@big.com", "domain": "big.com", "email_status": "valid", "score": "1", "is_chain": "yes"},
    {"email": "e@blocked.com", "domain": "blocked.com", "email_status": "valid", "score": "1", "is_chain": ""},
]
EX = ExcludeList(domains={"blocked.com"})


def test_disabled_without_key_does_nothing():
    c = InstantlyClient(api_key="")
    assert not c.is_available()
    with pytest.raises(InstantlyError):
        run_transfer(c, ROWS, EX, list_name="x", confirm=True)


@responses.activate
def test_dry_run_makes_no_requests():
    plan = run_transfer(InstantlyClient(api_key="k"), ROWS, EX, list_name="L", log=lambda *_: None)
    assert len(responses.calls) == 0
    assert [r["email"] for r in plan.candidates] == ["a@x.com", "b@y.com"]
    assert (plan.skipped_status, plan.skipped_chain, plan.skipped_excluded) == (1, 1, 1)


def test_lead_payload_has_custom_fields():
    l = to_lead(ROWS[0])
    assert l["custom_variables"] == {"score": 40.0, "top_signal": "no online booking"} and l["phone"] == "1"


@responses.activate
def test_confirm_creates_list_skips_existing_and_adds_to_list():
    responses.add(responses.POST, BASE + "/api/v2/leads/list", json={"items": [{"email": "b@y.com"}]})
    responses.add(responses.POST, BASE + "/api/v2/lead-lists", json={"id": "list-1", "name": "L"})
    responses.add(responses.POST, BASE + "/api/v2/leads/add", json={"leads_uploaded": 1, "total_sent": 1, "skipped_count": 0})
    plan = run_transfer(InstantlyClient(api_key="k"), ROWS, EX, list_name="L", confirm=True, log=lambda *_: None)
    assert plan.skipped_existing == 1
    add = json.loads(responses.calls[-1].request.body)
    assert add["list_id"] == "list-1" and "campaign_id" not in add and add["skip_if_in_workspace"] is True
    assert [l["email"] for l in add["leads"]] == ["a@x.com"]
    assert responses.calls[0].request.headers["Authorization"] == "Bearer k"
    assert all("/campaigns" not in c.request.url and "activate" not in c.request.url for c in responses.calls)


@responses.activate
def test_active_campaign_is_refused_and_nothing_uploaded():
    responses.add(responses.GET, BASE + "/api/v2/campaigns/camp-1", json={"status": 1})
    with pytest.raises(InstantlyError, match="draft/paused"):
        run_transfer(InstantlyClient(api_key="k"), ROWS, EX, campaign_id="camp-1", confirm=True, log=lambda *_: None)
    assert len(responses.calls) == 1  # yalnizca durum okuma


@responses.activate
def test_paused_campaign_allowed():
    responses.add(responses.GET, BASE + "/api/v2/campaigns/camp-2", json={"status": 2})
    responses.add(responses.POST, BASE + "/api/v2/leads/list", json={"items": []})
    responses.add(responses.POST, BASE + "/api/v2/leads/add", json={"leads_uploaded": 2, "total_sent": 2})
    run_transfer(InstantlyClient(api_key="k"), ROWS, EX, campaign_id="camp-2", confirm=True, log=lambda *_: None)
    assert json.loads(responses.calls[-1].request.body)["campaign_id"] == "camp-2"


def test_add_leads_requires_exactly_one_target():
    with pytest.raises(InstantlyError):
        InstantlyClient(api_key="k").add_leads([{"email": "a@b.com"}])
