"""Reachsmith Lead Engine CLI. Bu uygulama HICBIR ZAMAN e-posta gondermez.

Ornekler:
  python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 20 --source osm
  python run.py --profile phoenix_cleaning
  python run.py --profile phoenix_cleaning --dry-run
  python run.py history
  python run.py compare-apollo --apollo apollo.csv
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from datetime import datetime
from pathlib import Path

import config
from email_finder.verifier import get_verifier
from filters.exclude import ExcludeList
from icp_profile import ProfileError, list_profiles, load_profile
from pipeline import RunStats, estimate_run, format_summary, run_pipeline
from signals.registry import get_registry
from sources import REGISTRY, get_source
from sources.base import parse_location
from storage.cache import Cache
from storage.db import make_session_factory
from storage.history import format_history, list_runs
from storage.usage import Budget


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Nis + konum -> karar verici e-posta listesi (CSV + Excel + SQLite)")
    p.add_argument("--profile", help=f"profiles/<ad>.yaml (mevcut: {', '.join(list_profiles()) or '-'})")
    p.add_argument("--niche", help='orn. "commercial cleaning"')
    p.add_argument("--location", help='orn. "Phoenix, AZ"')
    p.add_argument("--limit", type=int, help="islenecek en fazla firma (konum basina; varsayilan 20)")
    p.add_argument("--source", choices=sorted(REGISTRY), help="lead kaynagi (varsayilan osm)")
    p.add_argument("--verifier", help="reoon|millionverifier|zerobounce|free|none|auto (varsayilan .env VERIFIER)")
    p.add_argument("--db", help="veritabani URL'si (varsayilan .env DATABASE_URL)")
    p.add_argument("--out", help="CSV yolu (varsayilan output/leads_<nis>_<konum>_<zaman>.csv); .xlsx ayni adla yazilir")
    p.add_argument("--exclude", help="exclude.csv yolu (varsayilan ./exclude.csv varsa)")
    p.add_argument("--include-chains", action="store_true", help="zincir/franchise firmalari da ciktiya dahil et")
    p.add_argument("--no-xlsx", action="store_true", help="Excel ciktisi uretme")
    p.add_argument("--no-cache", action="store_true", help="onbellegi kullanma")
    p.add_argument("--grid", type=int, default=1, help="Places buyuk bolge taramasi: n x n hucre (varsayilan 1)")
    p.add_argument("--llm", action="store_true",
                   help="UCRETLI: isim bulunamayan firmalarda Claude Haiku ile karar verici ara (ANTHROPIC_API_KEY gerekir; tavan .env)")
    p.add_argument("--dry-run", action="store_true", help="istek atmadan tahmini istek/kredi/maliyeti goster")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def cmd_history(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py history", description="Calistirma gecmisi")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--db")
    a = p.parse_args(argv)
    with make_session_factory(a.db)() as s:
        print(format_history(list_runs(s, a.limit)))
    return 0


def cmd_compare_apollo(argv: list[str]) -> int:
    from tools.compare_apollo import append_to_results, compare, ours_from_db, read_side, render_markdown
    p = argparse.ArgumentParser(prog="run.py compare-apollo",
                                description="Apollo CSV'sini bizim ciktimizla domain bazinda karsilastir -> RESULTS.md")
    p.add_argument("--apollo", required=True, help="Apollo'dan export edilen CSV")
    p.add_argument("--ours", help="bizim CSV (varsayilan: veritabanindaki tum firmalar/e-postalar)")
    p.add_argument("--db")
    p.add_argument("--results", default="RESULTS.md")
    a = p.parse_args(argv)
    apollo = read_side(a.apollo)
    if a.ours:
        ours = read_side(a.ours)
        ours_name = a.ours
    else:
        with make_session_factory(a.db)() as s:
            ours = ours_from_db(s)
        ours_name = "veritabani"
    c = compare(apollo, ours)
    md = render_markdown(c, Path(a.apollo).name, ours_name)
    append_to_results(md, a.results)
    print(md)
    print(f"\n-> {a.results} dosyasina eklendi.")
    return 0


def cmd_instantly(argv: list[str]) -> int:
    """Veri aktarimi (kapali; INSTANTLY_API_KEY gerekir). E-posta gondermez, kampanya baslatmaz."""
    from integrations.instantly.client import InstantlyClient, InstantlyError
    from integrations.instantly.transfer import DEFAULT_STATUSES, run_transfer
    from storage.export import build_rows
    p = argparse.ArgumentParser(prog="run.py instantly-export",
                                description="Bir calismanin lead'lerini Instantly LEAD LISTESINE aktar (varsayilan dry-run)")
    p.add_argument("--run", type=int, required=True, help="aktarilacak calisma no (python run.py history)")
    p.add_argument("--list-name", default="Reachsmith leads", help="olusturulacak lead listesi adi")
    p.add_argument("--list-id", help="mevcut lead listesine ekle")
    p.add_argument("--campaign-id", help="ISTEGE BAGLI: yalnizca draft/paused kampanya")
    p.add_argument("--statuses", default=",".join(DEFAULT_STATUSES))
    p.add_argument("--exclude")
    p.add_argument("--db")
    p.add_argument("--confirm", action="store_true", help="gercek aktarim (bayraksiz: yalnizca ne aktarilacagini goster)")
    a = p.parse_args(argv)
    client = InstantlyClient()
    if not client.is_available():
        print("INSTANTLY_API_KEY yok: Instantly modulu kapali, hicbir sey yapilmadi.")
        return 0
    exclude = ExcludeList.load(a.exclude or ("exclude.csv" if Path("exclude.csv").exists() else None))
    with make_session_factory(a.db)() as s:
        rows = build_rows(s, a.run, tuple(a.statuses.split(",")), include_chains=True)
    try:
        run_transfer(client, rows, exclude, list_name=a.list_name, list_id=a.list_id, campaign_id=a.campaign_id,
                     confirm=a.confirm, statuses=tuple(a.statuses.split(",")))
    except InstantlyError as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "instantly-export":
        return cmd_instantly(argv[1:])
    if argv and argv[0] == "history":
        return cmd_history(argv[1:])
    if argv and argv[0] == "compare-apollo":
        return cmd_compare_apollo(argv[1:])
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    profile = None
    try:
        if args.profile:
            profile = load_profile(args.profile)
    except ProfileError as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    niche = args.niche or (profile.niche if profile else None)
    locations = [args.location] if args.location else (profile.locations if profile else [])
    if not niche or not locations:
        print("Hata: --niche ve --location (veya --profile) gerekli", file=sys.stderr)
        return 2
    limit = args.limit or (profile.limit if profile else 20)
    source_name = args.source or (profile.source if profile else "osm")
    verifier_name = args.verifier or (profile.verifier if profile and profile.verifier else None)
    if limit < 1:
        print("Hata: --limit en az 1 olmali", file=sys.stderr)
        return 2

    sf = make_session_factory(args.db)
    budget = Budget(sf)
    try:
        if args.dry_run:  # tahmin icin anahtar gerekmez
            source = REGISTRY[source_name]()
            try:
                verifier = get_verifier(verifier_name, budget)
            except RuntimeError:
                verifier = get_verifier("none", budget)
                print(f"(dry-run: '{verifier_name}' anahtari yok; dogrulama kredisi tahmini atlandi)")
        else:
            source = get_source(source_name)
            verifier = get_verifier(verifier_name, budget)
    except (RuntimeError, ValueError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    source.budget = budget
    from extract.llm import HaikuExtractor
    llm = HaikuExtractor(enabled=True if args.llm else None)
    if args.llm and not llm.enabled and not args.dry_run:
        print("Hata: --llm icin .env icinde ANTHROPIC_API_KEY gerekli", file=sys.stderr)
        return 2
    if hasattr(source, "grid"):
        source.grid = args.grid

    if args.dry_run:
        print(f"[DRY-RUN] kaynak={source.name} dogrulayici={verifier.name} niche='{niche}' konumlar={locations} limit={limit}")
        for loc in locations:
            est = estimate_run(limit, source.name, verifier.name, budget, args.grid)
            print(f"  {loc}:")
            for line in est["lines"]:
                print("   -", line)
            if llm.enabled or args.llm:
                print("   -", llm.estimate_run(limit) + ("" if llm.enabled else " [ANTHROPIC_API_KEY yok: su an calismaz]"))
            for w in est["warnings"]:
                print("   ! UYARI:", w)
        print("Hicbir istek atilmadi, veritabanina yazilmadi.")
        return 0

    exclude_path = args.exclude or ("exclude.csv" if Path("exclude.csv").exists() else None)
    exclude = ExcludeList.load(exclude_path)
    cache = Cache(sf, enabled=not args.no_cache)
    print(f"Kaynak: {source.name} | Dogrulayici: {verifier.name} | DB: {args.db or config.DATABASE_URL} | "
          f"exclude: {len(exclude)} kayit | zincir: {'dahil' if args.include_chains else 'haric'}")
    include_chains = args.include_chains
    for loc in locations:
        stem = Path(args.out).with_suffix("") if args.out and len(locations) == 1 else \
            Path("output") / f"{slug(profile.name if profile else niche)}_{slug(loc)}_{datetime.now():%Y%m%d_%H%M%S}"
        out_csv = Path(args.out) if args.out and len(locations) == 1 else stem.with_suffix(".csv")
        registry = get_registry(parse_location(loc)[1])
        stats = run_pipeline(
            niche, loc, limit, source, verifier, sf, out_path=str(out_csv),
            xlsx_path=None if args.no_xlsx else str(out_csv.with_suffix(".xlsx")), budget=budget, exclude=exclude,
            cache=cache, registry=registry, profile=profile, include_chains=include_chains,
            hints=profile.hints if profile else None, grid=args.grid, llm=llm)
        print(format_summary(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
