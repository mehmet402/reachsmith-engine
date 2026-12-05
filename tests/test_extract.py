from crawler.site import Page, SiteData
from extract.decision_maker import clean_name, find_decision_maker, find_decision_makers, tier_of


def site(text, kind="about", jsonld=None, emails=None):
    return SiteData("https://x.com", pages=[Page("https://x.com/a", kind, text, jsonld or [])], emails=emails or {}, ok=True)


def test_same_line_name_title():
    dm = find_decision_maker(site("Our Team\nJohn Smith, Owner\nBob Jones, Cleaner"))
    assert (dm.first_name, dm.last_name, dm.title, dm.icp_fit) == ("John", "Smith", "Owner", "yes")


def test_card_layout_name_above_title():
    dm = find_decision_maker(site("Meet the Team\nMaria Garcia\nManaging Partner\nCriminal Defense"))
    assert (dm.first_name, dm.last_name, dm.title) == ("Maria", "Garcia", "Managing Partner")


def test_title_dash_name_and_credentials():
    dm = find_decision_maker(site("Founder & CEO - Robert O'Brien, Esq."))
    assert (dm.first_name, dm.last_name) == ("Robert", "O'Brien")
    assert tier_of(dm.title) == 1


def test_sentence_founded_by():
    dm = find_decision_maker(site("The company was founded by Linda Park in 2004 and serves Phoenix."))
    assert (dm.first_name, dm.last_name, dm.title) == ("Linda", "Park", "Founder")


def test_jsonld_person():
    ld = [{"@type": "Person", "name": "Sam Lee", "jobTitle": "President"}]
    dm = find_decision_maker(site("", jsonld=ld))
    assert (dm.first_name, dm.last_name, dm.source) == ("Sam", "Lee", "jsonld")


def test_ignores_testimonials_and_generic_text():
    t = '“Great service!” - Dana White, Owner at Cafe\nPhoenix Commercial Cleaning\nOur Owner\nContact Us Today'
    dm = find_decision_maker(site(t))
    assert dm.icp_fit == "no" and dm.first_name == ""


def test_partner_is_maybe_and_ranking():
    s = site("Tom Hill, Partner\nAnn Cole, Founder")
    r = find_decision_makers(s)
    assert [c.first_name for c in r] == ["Ann", "Tom"] and r[1].icp_fit == "maybe"


def test_email_fallback_only_personal():
    s = site("nothing here", emails={"info@x.com": "u", "jane.roe@x.com": "u"})
    dm = find_decision_maker(s)
    assert (dm.first_name, dm.last_name, dm.icp_fit, dm.source) == ("Jane", "Roe", "maybe", "email")
    assert find_decision_maker(site("x", emails={"info@x.com": "u"})).icp_fit == "no"


def test_clean_name_rejects_junk():
    assert clean_name("Contact Us") is None
    assert clean_name("Phoenix Cleaning Services") is None
    assert clean_name("Jane Roe Jr.") == ("Jane", "Roe")


def test_no_cross_line_names_and_no_led_by_firms():
    s = site("Cleaning Industry\nLudmila Tumova is the owner of Momentum.")
    dm = find_decision_maker(s)
    assert (dm.first_name, dm.last_name) == ("Ludmila", "Tumova")
    assert find_decision_maker(site("A team led by Fennemore Craig since 1990")).icp_fit == "no"


def test_sentence_like_line_is_not_title_card():
    dm = find_decision_maker(site("Common Questions\nOur partner network · real requests, 2026"))
    assert dm.icp_fit == "no"
    assert find_decision_maker(site("Janet Frickey\nAttorney At Law")).icp_fit == "no"
