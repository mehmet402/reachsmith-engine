"""Yerel web arayuzu. Acmak icin:  python web.py  ->  http://127.0.0.1:5000

Arayuz mevcut CLI'yi (run.py) arka planda calistirir; ayni korumalar gecerlidir.
Ucretli servis (Google Places / ucretli dogrulayici) kullanacak bir calisma, onay kutusu isaretlenmeden baslamaz.
Bu uygulama HICBIR ZAMAN e-posta gondermez.
"""
from __future__ import annotations

import io
import re
import os
import tempfile
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, url_for

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from email_finder.verifier import PAID  # noqa: E402
from icp_profile import PROFILES_DIR, ProfileError, list_profiles, load_profile  # noqa: E402
from filters.exclude import ExcludeList  # noqa: E402
from storage.usage import Budget  # noqa: E402
from sources import REGISTRY  # noqa: E402
from storage.db import make_session_factory  # noqa: E402
from storage.export import build_rows, write_csv, write_xlsx  # noqa: E402
from storage.history import list_runs  # noqa: E402
from storage.models import Run  # noqa: E402

VERIFIERS = ["auto", "free", "none", *sorted(PAID)]
ALL_STATUSES = ("valid", "catch_all", "mx_ok", "unverified", "invalid", "unknown")


# ---------------------------------------------------------------- isler (arka plan calismalari)
@dataclass
class Job:
    id: str
    kind: str                      # "tahmin" | "calistir"
    title: str
    argv: list[str]
    lines: list[str] = field(default_factory=list)
    done: bool = False
    rc: int | None = None
    started: datetime = field(default_factory=datetime.now)


class JobRunner:
    """run.py'yi alt surec olarak calistirir; ayni anda yalnizca bir gercek calisma."""

    def __init__(self, root: Path = ROOT):
        self.root = root
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def busy(self) -> Job | None:
        return next((j for j in self.jobs.values() if not j.done and j.kind == "calistir"), None)

    def start(self, kind: str, title: str, argv: list[str]) -> Job:
        job = Job(id=uuid.uuid4().hex[:10], kind=kind, title=title, argv=argv)
        with self.lock:
            self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    def _run(self, job: Job) -> None:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        try:
            proc = subprocess.Popen([sys.executable, "-u", "run.py", *job.argv], cwd=self.root, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace")
            for line in proc.stdout:  # type: ignore[union-attr]
                job.lines.append(line.rstrip("\n"))
            job.rc = proc.wait()
        except Exception as exc:  # pragma: no cover - beklenmeyen ortam hatasi
            job.lines.append(f"Hata: {exc}")
            job.rc = 1
        job.done = True


# ---------------------------------------------------------------- yardimcilar
def llm_active(use_llm: bool) -> bool:
    return (use_llm or config.LLM_DECISION_MAKER) and bool(os.getenv("ANTHROPIC_API_KEY", "").strip())


def paid_reasons(source: str, verifier: str, use_llm: bool = False) -> list[str]:
    """Bu ayarlarla para/kredi harcanabilecek servisler (bos liste = tamamen ucretsiz)."""
    out = []
    if llm_active(use_llm):
        out.append(f"Claude Haiku karar verici (en fazla ${config.MAX_LLM_USD_PER_RUN:.2f} / çalıştırma)")
    if source == "google_places":
        out.append("Google Places (ücretsiz kota aşılırsa ücretli)")
    v = (verifier or config.VERIFIER or "auto").lower()
    if v in PAID:
        out.append(f"{v} e-posta doğrulama kredisi")
    elif v == "auto":
        for name, cls in PAID.items():
            if cls().is_available():
                out.append(f"{name} e-posta doğrulama kredisi (.env'de anahtarı var, 'auto' bunu seçer)")
                break
    return out


def resolve_form(form, profiles_dir: Path = PROFILES_DIR) -> tuple[dict, list[str]]:
    """Formu dogrula -> (ayarlar, hatalar)."""
    errors: list[str] = []
    profile_name = (form.get("profile") or "").strip()
    profile = None
    if profile_name:
        try:
            profile = load_profile(profile_name, profiles_dir)
        except ProfileError as exc:
            errors.append(str(exc))
    niche = (form.get("niche") or "").strip() or (profile.niche if profile else "")
    location = (form.get("location") or "").strip()
    locations = [location] if location else (profile.locations if profile else [])
    try:
        limit = int(form.get("limit") or (profile.limit if profile else 20))
    except ValueError:
        limit = 0
    source = (form.get("source") or "").strip() or (profile.source if profile else "osm")
    verifier = (form.get("verifier") or "").strip() or (profile.verifier if profile and profile.verifier else "")
    if not niche:
        errors.append("Niş (sektör) gerekli: bir profil seç ya da niş yaz.")
    if not locations:
        errors.append("Konum gerekli: örn. Phoenix, AZ")
    if not 1 <= limit <= 500:
        errors.append("Firma sayısı 1 ile 500 arasında olmalı.")
    if source not in REGISTRY:
        errors.append(f"Bilinmeyen kaynak: {source}")
    if verifier and verifier not in VERIFIERS:
        errors.append(f"Bilinmeyen doğrulayıcı: {verifier}")
    settings = {"profile": profile_name, "niche": niche, "location": location, "locations": locations,
                "limit": limit, "source": source, "verifier": verifier,
                "include_chains": bool(form.get("include_chains")), "llm": bool(form.get("llm"))}
    return settings, errors


def build_argv(s: dict, dry_run: bool) -> list[str]:
    argv: list[str] = []
    if s["profile"]:
        argv += ["--profile", s["profile"]]
    argv += ["--niche", s["niche"]]
    if s["location"]:
        argv += ["--location", s["location"]]
    argv += ["--limit", str(s["limit"]), "--source", s["source"]]
    if s["verifier"]:
        argv += ["--verifier", s["verifier"]]
    if s["include_chains"]:
        argv.append("--include-chains")
    if s.get("llm"):
        argv.append("--llm")
    if dry_run:
        argv.append("--dry-run")
    return argv


# ---------------------------------------------------------------- uygulama
PROFILE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")


def profile_yaml(name: str, s: dict) -> str:
    import yaml
    data = {"description": f"Arayuzden kaydedildi ({datetime.now():%Y-%m-%d})", "niche": s["niche"],
            "locations": s["locations"], "source": s["source"], "limit": s["limit"]}
    if s["verifier"]:
        data["verifier"] = s["verifier"]
    data["filters"] = {"exclude_chains": not s["include_chains"]}
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def create_app(db_url: str | None = None, runner: JobRunner | None = None, root: Path | None = None,
               profiles_dir: Path | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB_URL"] = db_url
    root = root or ROOT
    profiles_dir = profiles_dir or PROFILES_DIR
    exclude_path = root / "exclude.csv"
    runner = runner or JobRunner()
    app.extensions["runner"] = runner
    sf = make_session_factory(db_url)

    @app.context_processor
    def _ctx():
        return {"nav": request.endpoint}

    def form_ctx(values: dict | None = None, errors=None, needs_confirm=None):
        return {"profiles": list_profiles(profiles_dir), "sources": sorted(REGISTRY), "verifiers": VERIFIERS,
                "default_verifier": config.VERIFIER, "v": values or {}, "errors": errors or [],
                "needs_confirm": needs_confirm or [], "busy": runner.busy(),
                "keys": {"Google Places": bool(config.GOOGLE_PLACES_API_KEY),
                         **{n: c().is_available() for n, c in PAID.items()},
                         "Claude (Haiku)": bool(os.getenv("ANTHROPIC_API_KEY", "").strip())},
                "llm_max_usd": config.MAX_LLM_USD_PER_RUN}

    @app.get("/")
    def index():
        return render_template("index.html", **form_ctx(request.args))

    @app.post("/baslat")
    def start():
        action = request.form.get("action", "tahmin")
        s, errors = resolve_form(request.form, profiles_dir)
        if errors:
            return render_template("index.html", **form_ctx(request.form, errors)), 400
        title = f"{s['niche']} / {', '.join(s['locations'])} / {s['limit']} firma"
        if action == "profil":
            name = (request.form.get("profile_name") or "").strip().lower()
            if not PROFILE_NAME_RE.match(name):
                return render_template("index.html", **form_ctx(request.form, [
                    "Profil adı 2-41 karakter olmalı: küçük harf, rakam, - ve _ (örn. denver_hukuk)."])), 400
            path = profiles_dir / f"{name}.yaml"
            if path.exists() and not request.form.get("overwrite"):
                return render_template("index.html", **form_ctx(request.form, [
                    f"'{name}' adında bir profil zaten var. Başka bir ad seç."])), 409
            profiles_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(profile_yaml(name, s), encoding="utf-8")
            return redirect(url_for("index", profile=name, kaydedildi=name))
        if action != "calistir":
            job = runner.start("tahmin", "Tahmin: " + title, build_argv(s, dry_run=True))
            return redirect(url_for("job_page", job_id=job.id))
        if s["llm"] and not llm_active(True):
            return render_template("index.html", **form_ctx(
                request.form, ["Haiku için .env dosyasına ANTHROPIC_API_KEY girilmeli."])), 400
        paid = paid_reasons(s["source"], s["verifier"], s["llm"])
        if paid and not request.form.get("confirm_paid"):
            return render_template("index.html", **form_ctx(request.form, needs_confirm=paid)), 400
        if runner.busy():
            return render_template("index.html", **form_ctx(
                request.form, ["Zaten bir çalıştırma sürüyor, bitmesini bekle."])), 409
        job = runner.start("calistir", title, build_argv(s, dry_run=False))
        return redirect(url_for("job_page", job_id=job.id))

    @app.get("/is/<job_id>")
    def job_page(job_id):
        job = runner.jobs.get(job_id) or abort(404)
        return render_template("job.html", job=job)

    @app.get("/is/<job_id>/durum")
    def job_status(job_id):
        job = runner.jobs.get(job_id) or abort(404)
        return jsonify({"done": job.done, "rc": job.rc, "lines": job.lines})

    @app.get("/gecmis")
    def history():
        with sf() as s:
            runs = list_runs(s, 100)
        return render_template("history.html", runs=runs)

    def _rows(run_id: int, all_statuses: bool):
        with sf() as s:
            run = s.get(Run, run_id) or abort(404)
            rows = build_rows(s, run_id, ALL_STATUSES if all_statuses else
                              ("valid", "catch_all", "mx_ok", "unverified"), include_chains=True)
        return run, rows

    @app.get("/calisma/<int:run_id>")
    def run_page(run_id):
        run, rows = _rows(run_id, request.args.get("hepsi") == "1")
        only_dm = request.args.get("karar") == "1"
        if only_dm:
            rows = [r for r in rows if r["first_name"]]
        return render_template("run.html", run=run, rows=rows, hepsi=request.args.get("hepsi") == "1", only_dm=only_dm)

    @app.get("/calisma/<int:run_id>/indir.<fmt>")
    def download(run_id, fmt):
        run, rows = _rows(run_id, False)
        name = f"reachsmith_{run.id}_{run.niche}_{run.location}".replace(" ", "-").replace(",", "")
        if fmt == "csv":
            path = Path(tempfile.mkdtemp()) / "leads.csv"
            write_csv(rows, path)
            data = path.read_bytes()
            path.unlink(missing_ok=True)
            return send_file(io.BytesIO(data), mimetype="text/csv", as_attachment=True, download_name=name + ".csv")
        if fmt == "xlsx":
            path = Path(tempfile.mkdtemp()) / "leads.xlsx"
            write_xlsx(rows, path, {"run": run.id, "niche": run.niche, "location": run.location})
            data = path.read_bytes()
            path.unlink(missing_ok=True)
            return send_file(io.BytesIO(data), as_attachment=True, download_name=name + ".xlsx",
                             mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        abort(404)

    @app.route("/haric", methods=["GET", "POST"])
    def exclude():
        msg = ""
        if request.method == "POST":
            text = request.form.get("content", "").replace("\r\n", "\n")
            exclude_path.write_text(text.strip() + "\n", encoding="utf-8")
            msg = "Kaydedildi."
        content = exclude_path.read_text(encoding="utf-8-sig") if exclude_path.exists() else "email\n"
        ex = ExcludeList.load(exclude_path)
        return render_template("exclude.html", content=content, n_emails=len(ex.emails),
                               n_domains=len(ex.domains), msg=msg)

    @app.post("/calisma/<int:run_id>/haric-tut")
    def exclude_run(run_id):
        """Bu calismanin domainlerini exclude.csv'ye ekle (or. Instantly'ye yuklendikten sonra tekrar cikmasin)."""
        _, rows = _rows(run_id, False)
        ex = ExcludeList.load(exclude_path)
        new = sorted({r["domain"] for r in rows if r["domain"] and not ex.blocks_domain(r["domain"])})
        if new:
            old = exclude_path.read_text(encoding="utf-8-sig") if exclude_path.exists() else "email\n"
            exclude_path.write_text(old.rstrip("\n") + f"\n# calisma #{run_id}\n" + "\n".join(new) + "\n",
                                    encoding="utf-8")
        return redirect(url_for("exclude", eklendi=len(new)))

    @app.get("/ayarlar")
    def settings():
        budget = Budget(sf)
        services = []
        for svc in sorted(set(budget.monthly_limits) | set(budget.free_quota)):
            services.append({"name": svc, "month": budget.month_used(svc),
                             "limit": budget.monthly_limits.get(svc), "free": budget.free_quota.get(svc),
                             "day": budget.day_used(svc) if svc in budget.daily_limits else None,
                             "day_limit": budget.daily_limits.get(svc)})
        limits = {"Places isteği / çalıştırma": config.MAX_PLACES_REQUESTS_PER_RUN,
                  "Doğrulama kredisi / çalıştırma": config.MAX_VERIFICATIONS_PER_RUN,
                  "Haiku isteği / çalıştırma": config.MAX_LLM_CALLS_PER_RUN,
                  "Haiku harcama tavanı / çalıştırma": f"${config.MAX_LLM_USD_PER_RUN:.2f}",
                  "Site başına bekleme (sn)": config.CRAWL_DELAY_SECONDS}
        return render_template("settings.html", services=services, limits=limits,
                               verifier=config.VERIFIER, llm_on=config.LLM_DECISION_MAKER,
                               env_exists=(root / ".env").exists(), **{"keys": form_ctx()["keys"]})

    @app.get("/nasil")
    def howto():
        return render_template("howto.html", profiles=list_profiles(profiles_dir))

    return app
