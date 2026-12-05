import responses

from sources.google_places import SEARCH_URL, GooglePlacesSource, grid_cells
from sources.osm import NOMINATIM_URL, OVERPASS_URLS, OSMSource, build_overpass_query, niche_rule
import pytest
from sources import get_source


def test_niche_rule_known_and_fallback():
    assert "office=lawyer" in niche_rule("Law Firm")["tags"]
    r = niche_rule("pool cleaning")
    assert r["tags"] == [] and "pool" in r["name_regex"] and "cleaning" in r["name_regex"]


def test_overpass_query_has_website_filter_and_limit():
    q = build_overpass_query((1, 2, 3, 4), niche_rule("law firm"), 60)
    assert '"office"="lawyer"' in q and "(1,2,3,4)" in q and "out center tags 60" in q


def test_parse_elements_dedups_and_skips_without_site():
    els = [
        {"type": "node", "id": 1, "lat": 1, "lon": 2, "tags": {"name": "A Law", "website": "https://www.a.com/x", "office": "lawyer"}},
        {"type": "way", "id": 2, "center": {"lat": 3, "lon": 4}, "tags": {"name": "A Law 2", "website": "http://a.com"}},
        {"type": "node", "id": 3, "tags": {"name": "No Site"}},
        {"type": "node", "id": 4, "tags": {"name": "B", "contact:website": "b.com", "addr:city": "Denver"}},
    ]
    out = OSMSource.parse_elements(els, "Phoenix, AZ", "law firm", 10)
    assert [c.domain for c in out] == ["a.com", "b.com"]
    assert out[0].city == "Phoenix" and out[0].state == "AZ" and out[1].city == "Denver"


@responses.activate
def test_osm_search_end_to_end_mocked():
    responses.add(responses.GET, NOMINATIM_URL, json=[{"boundingbox": ["33.0", "33.9", "-112.5", "-111.9"]}])
    responses.add(responses.POST, OVERPASS_URLS[0], json={"elements": [
        {"type": "node", "id": 9, "lat": 1, "lon": 1, "tags": {"name": "Clean Co", "website": "cleanco.com"}}]})
    src = OSMSource(gap=0)
    res = src.search("commercial cleaning", "Phoenix, AZ", 5)
    assert len(res) == 1 and res[0].name == "Clean Co"
    assert "ReachsmithLeadEngine" in responses.calls[0].request.headers["User-Agent"]


def test_google_places_disabled_without_key():
    assert not GooglePlacesSource(api_key="").is_available()
    with pytest.raises(RuntimeError):
        GooglePlacesSource(api_key="").search("x", "y", 1)


def test_get_source_unavailable(monkeypatch):
    import config
    monkeypatch.setattr(config, "GOOGLE_PLACES_API_KEY", "")
    with pytest.raises(RuntimeError):
        get_source("google_places")


@responses.activate
def test_google_places_search_pagination_and_cost():
    responses.add(responses.POST, SEARCH_URL, json={
        "places": [{"id": "p1", "displayName": {"text": "Acme"}, "websiteUri": "https://acme.com", "rating": 4.5, "userRatingCount": 10}],
        "nextPageToken": "t"})
    responses.add(responses.POST, SEARCH_URL, json={
        "places": [{"id": "p2", "displayName": {"text": "NoSite"}}, {"id": "p3", "displayName": {"text": "Beta"}, "websiteUri": "beta.com"}]})
    src = GooglePlacesSource(api_key="k")
    res = src.search("law firm", "Denver, CO", 10)
    assert [c.source_id for c in res] == ["p1", "p3"]
    assert all(c.restricted for c in res)
    assert src.cost_usd == pytest.approx(0.07)
    assert responses.calls[0].request.headers["X-Goog-Api-Key"] == "k"


def test_grid_cells_cover_bbox():
    cells = grid_cells((0, 0, 10, 10), 2)
    assert len(cells) == 4 and cells[0] == (0, 0, 5, 5) and cells[-1] == (5, 5, 10, 10)


def test_exclude_regex_and_tag_priority():
    rule = niche_rule("law firm")
    els = [
        {"type": "node", "id": 1, "tags": {"name": "Metro Law Enforcement Credit Union", "website": "cu.com"}},
        {"type": "node", "id": 2, "tags": {"name": "Smith Partners", "website": "smith.com", "office": "lawyer"}},
    ]
    out = OSMSource.parse_elements(els, "Denver, CO", "law firm", 10, rule)
    assert [c.domain for c in out] == ["smith.com"]


@responses.activate
def test_overpass_retries_on_busy_then_succeeds():
    responses.add(responses.POST, OVERPASS_URLS[0], status=502, body="busy")
    responses.add(responses.POST, OVERPASS_URLS[1], status=200, body="<html>not json</html>")
    responses.add(responses.POST, OVERPASS_URLS[0], json={"elements": [{"id": 1}]})
    src = OSMSource(gap=0, backoff=0)
    assert src._overpass("q") == [{"id": 1}]


@responses.activate
def test_places_request_cap_and_field_mask():
    from storage.usage import Budget
    for i in range(5):
        responses.add(responses.POST, SEARCH_URL, json={
            "places": [{"id": f"p{i}", "displayName": {"text": "A"}, "websiteUri": f"https://s{i}.com"}],
            "nextPageToken": "t"})
    src = GooglePlacesSource(api_key="k")
    src.budget = Budget(None, run_limits={"places": 2}, monthly_limits={"google_places": 1000},
                        free_quota={"google_places": 1000})
    res = src.search("law firm", "Denver, CO", 50)
    assert len(res) == 2 and src.requests_made == 2 and len(responses.calls) == 2  # 3. istek atilmadi
    assert any("doldu" in w for w in src.warnings)
    mask = responses.calls[0].request.headers["X-Goog-FieldMask"]
    assert "places.websiteUri" in mask and "places.reviews" not in mask and "places.photos" not in mask
    assert src.budget.run_usd["google_places"] == 0  # ucretsiz kota icinde


def test_niche_rule_hints_merge():
    r = niche_rule("law firm", {"keywords": ["attorney at law"], "osm_tags": ["office=notary"], "exclude_regex": "bail"})
    assert "office=notary" in r["tags"] and "attorney" in r["extra_regex"] and "bail" in r["exclude_regex"]
    assert 'name"~"(^|[^A-Za-z])(attorney' in build_overpass_query((1, 2, 3, 4), r, 5)
