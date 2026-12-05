"""Reachsmith Lead Engine CLI.

Ornek:
  python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 20 --source osm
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
from pipeline import format_summary, run_pipeline
from sources import REGISTRY, get_source
from storage.db import make_session_factory


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Niş + konum -> doğrulanmış karar verici e-posta listesi (CSV + SQLite)")
    p.add_argument("--niche", required=True, help='örn. "commercial cleaning"')
    p.add_argument("--location", required=True, help='örn. "Phoenix, AZ"')
    p.add_argument("--limit", type=int, default=20, help="işlenecek en fazla firma (varsayılan 20)")
    p.add_argument("--source", default="osm", choices=sorted(REGISTRY), help="lead kaynağı (varsayılan osm)")
    p.add_argument("--verifier", default=None, help="auto|free|millionverifier|reoon|zerobounce (varsayılan .env VERIFIER)")
    p.add_argument("--db", default=None, help="veritabanı URL'si (varsayılan .env DATABASE_URL)")
    p.add_argument("--out", default=None, help="CSV yolu (varsayılan output/leads_<niş>_<konum>_<zaman>.csv)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if args.limit < 1:
        print("--limit en az 1 olmali", file=sys.stderr)
        return 2
    try:
        source = get_source(args.source)
        verifier = get_verifier(args.verifier)
    except (RuntimeError, ValueError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 2
    out = args.out or str(Path("output") / f"leads_{slug(args.niche)}_{slug(args.location)}_{datetime.now():%Y%m%d_%H%M%S}.csv")
    print(f"Kaynak: {source.name} | Dogrulayici: {verifier.name} | DB: {args.db or config.DATABASE_URL}")
    stats = run_pipeline(args.niche, args.location, args.limit, source, verifier, make_session_factory(args.db), out_path=out)
    print(format_summary(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
