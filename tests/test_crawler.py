import responses

from crawler.fetcher import PoliteFetcher
from crawler.site import crawl_site, extract_emails

HOME = """<html><head><title>Acme</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"LocalBusiness","name":"Acme Cleaning","telephone":"602-555-0100",
"address":{"streetAddress":"1 Main St","addressLocality":"Phoenix","addressRegion":"AZ"}}</script></head>
<body><a href="/about-us">About</a><a href="/our-team">Team</a><a href="https://other.com/contact">x</a>
<a href="mailto:info@acme.com?subject=hi">mail</a><p>Sales: sales [at] acme [dot] com  logo@2x.png img@sentry.io</p></body></html>"""


def test_extract_emails_filters_junk():
    t = "a@b.com Jane.Roe@Acme.COM x@2x.png foo@example.com john.doe@acme.com"
    assert extract_emails(t) == {"a@b.com", "jane.roe@acme.com"}
    assert extract_emails("write: sales (at) acme (dot) com") == {"sales@acme.com"}


@responses.activate
def test_crawl_site_follows_links_respects_robots():
    responses.add(responses.GET, "https://acme.com/robots.txt", body="User-agent: *\nDisallow: /our-team\n")
    responses.add(responses.GET, "https://acme.com", body=HOME, content_type="text/html")
    responses.add(responses.GET, "https://acme.com/about-us", body="<p>Owner: Jane Roe jane@acme.com</p>", content_type="text/html")
    responses.add(responses.GET, "https://acme.com/contact", status=404)
    responses.add(responses.GET, "https://acme.com/our-team", body="SECRET", content_type="text/html")
    f = PoliteFetcher(delay=0)
    data = crawl_site(f, "https://acme.com")
    assert data.ok
    assert set(data.emails) == {"info@acme.com", "sales@acme.com", "jane@acme.com"}
    assert data.org["name"] == "Acme Cleaning" and "Phoenix" in data.org["address"]
    assert f.blocked_by_robots == 1
    assert not any("SECRET" in p.text for p in data.pages)
    assert not any(c.request.url.startswith("https://other.com") for c in responses.calls)


@responses.activate
def test_crawl_site_unreachable():
    import requests
    responses.add(responses.GET, "https://dead.com/robots.txt", body=requests.ConnectionError("x"))
    responses.add(responses.GET, "https://dead.com", body=requests.ConnectionError("x"))
    assert not crawl_site(PoliteFetcher(delay=0), "https://dead.com").ok


@responses.activate
def test_robots_5xx_blocks_all():
    responses.add(responses.GET, "https://x.com/robots.txt", status=503)
    assert PoliteFetcher(delay=0).get("https://x.com") is None


def test_candidate_urls():
    from crawler.site import candidate_urls
    assert candidate_urls("https://acme.com") == ["https://acme.com", "https://www.acme.com/", "http://acme.com/", "http://www.acme.com/"]
    assert candidate_urls("www.acme.com/phoenix/")[0] == "https://www.acme.com/phoenix/"
    assert "https://www.acme.com/" in candidate_urls("www.acme.com/phoenix/")


@responses.activate
def test_crawl_falls_back_to_www_on_conn_error():
    import requests
    responses.add(responses.GET, "https://acme.com/robots.txt", body=requests.ConnectionError("x"))
    responses.add(responses.GET, "https://acme.com", body=requests.ConnectionError("x"))
    responses.add(responses.GET, "https://www.acme.com/robots.txt", status=404)
    responses.add(responses.GET, "https://www.acme.com/", body="<p>hi info@acme.com</p>", content_type="text/html")
    responses.add(responses.GET, "https://www.acme.com/contact", status=404)
    responses.add(responses.GET, "https://www.acme.com/about", status=404)
    responses.add(responses.GET, "https://www.acme.com/team", status=404)
    data = crawl_site(PoliteFetcher(delay=0), "https://acme.com")
    assert data.ok and "info@acme.com" in data.emails and data.error == ""


@responses.activate
def test_captcha_is_not_bypassed():
    responses.add(responses.GET, "https://cap.com/robots.txt", status=404)
    responses.add(responses.GET, "https://cap.com", status=202, content_type="text/html",
                  body='<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/?r=%2F">')
    data = crawl_site(PoliteFetcher(delay=0), "https://cap.com")
    assert not data.ok and data.error == "captcha"
    assert not any("www.cap.com" in c.request.url for c in responses.calls)  # engelde varyant denenmez


@responses.activate
def test_403_reason_recorded():
    responses.add(responses.GET, "https://blk.com/robots.txt", status=404)
    responses.add(responses.GET, "https://blk.com", status=403, content_type="text/html", body="no")
    data = crawl_site(PoliteFetcher(delay=0), "https://blk.com")
    assert data.error == "status:403" and len([c for c in responses.calls if "robots" not in c.request.url]) == 1
