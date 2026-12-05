import csv

from storage.db import known_domains, make_session_factory
from storage.export import COLUMNS, build_rows, write_csv
from storage.models import Company, Contact, CostEvent, LeadEmail, Run


def seed(session):
    run = Run(niche="law firm", location="Denver, CO", source="osm")
    session.add(run); session.flush()
    c = Company(domain="a.com", name="A Law", website="https://a.com", city="Denver", state="CO", run_id=run.id)
    ct = Contact(first_name="Jane", last_name="Roe", title="Owner", icp_fit="yes")
    c.contacts.append(ct); session.add(c); session.flush()
    c.emails += [LeadEmail(email="jane@a.com", status="mx_ok", email_source="pattern", contact_id=ct.id),
                 LeadEmail(email="info@a.com", status="invalid", email_source="website"),
                 LeadEmail(email="x@a.com", status="valid", email_source="website")]
    c.costs += [CostEvent(kind="places", usd=0.02, units=1), CostEvent(kind="verify", usd=0.02, units=3)]
    session.commit()
    return run


def test_dedup_domain_and_export(tmp_path):
    sf = make_session_factory("sqlite://")
    with sf() as s:
        run = seed(s)
        assert known_domains(s) == {"a.com"}
        rows = build_rows(s, run.id)
        assert [r["email"] for r in rows] == ["jane@a.com", "x@a.com"]  # invalid elendi
        assert rows[0]["first_name"] == "Jane" and rows[1]["first_name"] == ""
        assert rows[0]["cost_usd"] == 0.02  # sirket maliyeti 0.04 / 2 satir
        p = write_csv(rows, tmp_path / "o" / "leads.csv")
    with open(p, encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        assert r.fieldnames == COLUMNS and COLUMNS[:5] == ["email", "first_name", "last_name", "company_name", "website"]
        assert len(list(r)) == 2
