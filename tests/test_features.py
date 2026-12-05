import json

import responses

from crawler.features import copyright_year, page_features
from crawler.fetcher import PoliteFetcher
from crawler.site import SiteData, crawl_site
from bs4 import BeautifulSoup

HOME = """<html><head><meta name="viewport" content="width=device-width"></head><body>
<script src="https://assets.calendly.com/x.js"></script><script src="//embed.tawk.to/abc"></script>
<form><input name="name"><input name="email"><textarea></textarea></form>
<form role="search"><input name="s"></form>
<a href="/careers">Careers</a><a href="/locations/austin">Austin</a><a href="/franchise">Franchise</a>
<p>Own a franchise today. © 2019 Acme Inc. All rights reserved.</p></body></html>"""


def feats(html):
    soup = BeautifulSoup(html, "lxml")
    return page_features(soup, html, soup.get_text("\n"))


def test_page_features_detects_vendors_forms_and_year():
    f = feats(HOME)
    assert f["booking"] and f["chat_widget"] and f["contact_form"] and f["viewport"]
    assert f["copyright_year"] == 2019 and f["careers_link"] and f["franchise_text"] and f["franchise_link"]
    assert f["location_links"] == 1


def test_page_features_absent():
    f = feats("<html><body><p>Hello</p><form role='search'><input name='q'></form></body></html>")
    assert not (f["booking"] or f["chat_widget"] or f["contact_form"] or f["viewport"] or f["careers_link"])
    assert f["copyright_year"] is None


def test_copyright_year_ranges_and_future_guard():
    assert copyright_year("Copyright © 2015-2021 Foo") == 2021
    assert copyright_year("(c) nothing") is None
    assert copyright_year("© 2099", max_year=2027) is None


@responses.activate
def test_crawl_collects_careers_and_roundtrips_json():
    responses.add(responses.GET, "https://a.com/robots.txt", status=404)
    responses.add(responses.GET, "https://a.com", body=HOME, content_type="text/html")
    responses.add(responses.GET, "https://a.com/careers", content_type="text/html",
                  body="<h1>Careers</h1><p>Open positions: Cleaner. Apply now</p><a href='https://indeed.com/x'>i</a>")
    for p in ("contact", "about", "team"):
        responses.add(responses.GET, f"https://a.com/{p}", status=404)
    d = crawl_site(PoliteFetcher(delay=0), "https://a.com")
    assert d.https and any(p.kind == "careers" for p in d.pages)
    f = d.features
    assert f["hiring_text"] and f["job_board_link"] and f["copyright_year"] == 2019
    d2 = SiteData.from_dict(json.loads(json.dumps(d.to_dict())))
    assert d2.features == f and d2.pages[0].url == d.pages[0].url and d2.https
