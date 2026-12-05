from filters.exclude import ExcludeList
from tools.compare_apollo import compare, read_side, render_markdown


def test_exclude_list_parsing(tmp_path):
    p = tmp_path / "exclude.csv"
    p.write_text("email\n# yorum\nA@X.com\n@Big.com\nclient.org\nhttps://www.shop.net/\n", encoding="utf-8")
    ex = ExcludeList.load(p)
    assert ex.blocks_email("a@x.com") and not ex.blocks_email("b@x.com")
    assert ex.blocks_email("anyone@big.com") and ex.blocks_domain("mail.big.com")
    assert ex.blocks_domain("client.org") and ex.blocks_domain("shop.net") and not ex.blocks_domain("other.org")
    assert len(ExcludeList.load(tmp_path / "yok.csv")) == 0


def test_compare_apollo(tmp_path):
    a = tmp_path / "apollo.csv"
    a.write_text("First Name,Email,Company,Website\nJo,jo@a.com,A,https://www.a.com\nBo,,B,b.com\n"
                 "Cy,cy@c.com,C,c.com\nDi,di@d.com,D,d.com\n", encoding="utf-8")
    ours = {"a.com": {"jo@a.com", "x@a.com"}, "b.com": {"bo@b.com"}, "c.com": set(), "e.com": {"e@e.com"}, "d.com": set()}
    ap = read_side(a)
    assert ap["b.com"] == set() and ap["a.com"] == {"jo@a.com"}
    c = compare(ap, ours)
    assert c.common == ["a.com", "b.com", "c.com", "d.com"]
    assert c.both_have_email == ["a.com"] and c.same_email_domains == 1
    assert c.only_our_email == ["b.com"] and c.only_apollo_email == ["c.com", "d.com"]
    assert c.our_only_companies == 1 and c.apollo_only_companies == 0
    md = render_markdown(c, "apollo.csv", "db")
    assert "Ortak firma" in md and "| 4 |" in md
