"""Web arayuzu: gercek alt surec/istek yok; JobRunner sahte."""
import pytest

import config
from email_finder import verifier as verifier_mod
from storage.db import make_session_factory
from tests.test_storage import seed
from webui.app import Job, build_argv, create_app, paid_reasons, resolve_form


class FakeRunner:
    def __init__(self):
        self.jobs = {}
        self.started = []

    def busy(self):
        return next((j for j in self.jobs.values() if not j.done and j.kind == "calistir"), None)

    def start(self, kind, title, argv):
        job = Job(id=f"j{len(self.jobs)}", kind=kind, title=title, argv=argv, lines=["ok"], done=True, rc=0)
        self.jobs[job.id] = job
        self.started.append((kind, argv))
        return job


@pytest.fixture
def env(tmp_path, monkeypatch):
    for name, cls in verifier_mod.PAID.items():
        monkeypatch.setattr(cls, "is_available", lambda self: False)
    monkeypatch.setattr(config, "VERIFIER", "auto")
    url = f"sqlite:///{tmp_path / 't.db'}"
    with make_session_factory(url)() as s:
        run = seed(s)
    runner = FakeRunner()
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "phoenix_cleaning.yaml").write_text("niche: commercial cleaning\nlocations: ['Phoenix, AZ']\n", encoding="utf-8")
    app = create_app(url, runner=runner, root=tmp_path, profiles_dir=profiles)
    app.config["TMP"] = tmp_path
    c = app.test_client()
    c.tmp = tmp_path
    return c, runner, run.id


def test_pages_render(env):
    c, _, run_id = env
    for path in ("/", "/gecmis", "/nasil", "/haric", "/ayarlar", f"/calisma/{run_id}"):
        r = c.get(path)
        assert r.status_code == 200, path
    page = c.get(f"/calisma/{run_id}").get_data(as_text=True)
    assert "jane@a.com" in page and "info@a.com" not in page  # invalid varsayilan gizli
    assert "info@a.com" in c.get(f"/calisma/{run_id}?hepsi=1").get_data(as_text=True)


def test_estimate_is_dry_run(env):
    c, runner, _ = env
    r = c.post("/baslat", data={"niche": "law firm", "location": "Denver, CO", "limit": "5", "action": "tahmin"})
    assert r.status_code == 302
    kind, argv = runner.started[-1]
    assert kind == "tahmin" and "--dry-run" in argv and argv[argv.index("--location") + 1] == "Denver, CO"


def test_free_run_starts_without_confirm(env):
    c, runner, _ = env
    r = c.post("/baslat", data={"niche": "law firm", "location": "Denver, CO", "limit": "5", "source": "osm",
                                "verifier": "free", "action": "calistir"})
    assert r.status_code == 302 and runner.started[-1][0] == "calistir"
    assert "--dry-run" not in runner.started[-1][1]


def test_paid_run_needs_confirm(env):
    c, runner, _ = env
    data = {"niche": "law firm", "location": "Denver, CO", "limit": "5", "source": "google_places",
            "verifier": "free", "action": "calistir"}
    r = c.post("/baslat", data=data)
    assert r.status_code == 400 and not runner.started
    assert "onaylıyorum" in r.get_data(as_text=True)
    r = c.post("/baslat", data={**data, "confirm_paid": "1"})
    assert r.status_code == 302 and runner.started[-1][0] == "calistir"


def test_validation_errors(env):
    c, runner, _ = env
    r = c.post("/baslat", data={"niche": "", "location": "", "limit": "0", "action": "tahmin"})
    assert r.status_code == 400 and not runner.started


def test_downloads(env):
    c, _, run_id = env
    r = c.get(f"/calisma/{run_id}/indir.csv")
    assert r.status_code == 200 and b"jane@a.com" in r.data and b"info@a.com" not in r.data
    r = c.get(f"/calisma/{run_id}/indir.xlsx")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    assert c.get(f"/calisma/{run_id}/indir.pdf").status_code == 404


def test_paid_reasons(monkeypatch):
    for cls in verifier_mod.PAID.values():
        monkeypatch.setattr(cls, "is_available", lambda self: False)
    assert paid_reasons("osm", "free") == []
    assert paid_reasons("osm", "auto") == []
    assert paid_reasons("google_places", "none")
    assert paid_reasons("osm", "reoon")
    monkeypatch.setattr(verifier_mod.PAID["reoon"], "is_available", lambda self: True)
    assert paid_reasons("osm", "auto")  # auto anahtarli servisi secer


def test_profile_argv():
    s, errors = resolve_form({"profile": "phoenix_cleaning", "limit": "3"})  # gercek profiles/ klasoru
    assert not errors and s["niche"] == "commercial cleaning"
    argv = build_argv(s, dry_run=True)
    assert argv[:2] == ["--profile", "phoenix_cleaning"] and "--location" not in argv


def test_llm_needs_key_then_confirm(env, monkeypatch):
    c, runner, _ = env
    data = {"niche": "law firm", "location": "Denver, CO", "limit": "5", "source": "osm", "verifier": "free",
            "llm": "1", "action": "calistir"}
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = c.post("/baslat", data=data)
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.get_data(as_text=True) and not runner.started
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert c.post("/baslat", data=data).status_code == 400 and not runner.started  # onay yok
    r = c.post("/baslat", data={**data, "confirm_paid": "1"})
    assert r.status_code == 302 and "--llm" in runner.started[-1][1]


def test_save_profile(env):
    c, runner, _ = env
    data = {"niche": "law firm", "location": "Denver, CO", "limit": "7", "source": "osm", "action": "profil"}
    assert c.post("/baslat", data={**data, "profile_name": "Bad Name!"}).status_code == 400
    r = c.post("/baslat", data={**data, "profile_name": "denver_hukuk"})
    assert r.status_code == 302 and not runner.started
    from icp_profile import load_profile
    p = load_profile("denver_hukuk", c.tmp / "profiles")
    assert p.niche == "law firm" and p.locations == ["Denver, CO"] and p.limit == 7 and p.exclude_chains
    assert c.post("/baslat", data={**data, "profile_name": "denver_hukuk"}).status_code == 409
    assert "denver_hukuk" in c.get("/").get_data(as_text=True)


def test_exclude_editor_and_run_exclude(env):
    c, _, run_id = env
    r = c.post("/haric", data={"content": "email\nfoo@bar.com\nrakip.com\n"})
    assert r.status_code == 200 and (c.tmp / "exclude.csv").read_text(encoding="utf-8").count("\n") == 3
    assert "Kaydedildi" in r.get_data(as_text=True)
    r = c.post(f"/calisma/{run_id}/haric-tut")
    assert r.status_code == 302
    text = (c.tmp / "exclude.csv").read_text(encoding="utf-8")
    assert "a.com" in text and "rakip.com" in text
    c.post(f"/calisma/{run_id}/haric-tut")  # ikinci kez eklemez
    assert (c.tmp / "exclude.csv").read_text(encoding="utf-8").count("a.com") == 1
