"""Skorlama: sinyal agirliklari scoring.yaml'den; 0-100 skor, 'neden' ve top_signal uretir."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from signals.engine import SignalHit

SCORING_FILE = Path(__file__).resolve().parent.parent / "scoring.yaml"


def load_scoring(path: Path = SCORING_FILE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@dataclass
class ScoreResult:
    score: float = 0.0
    reasons: list[tuple[str, float]] = field(default_factory=list)   # (aciklama, puan) buyukten kucuge
    top_signal: str = ""
    hits: list[tuple[SignalHit, float, str]] = field(default_factory=list)  # (hit, agirlik, ifade)

    @property
    def reasons_text(self) -> str:
        return "; ".join(f"+{p:g} {r}" for r, p in self.reasons)


def _phrase(cfg_sig: dict, hit: SignalHit, lang: str) -> str:
    tpl = cfg_sig.get(lang) or cfg_sig.get("en") or hit.name
    try:
        return tpl.format(**hit.detail)
    except (KeyError, IndexError):
        return tpl


def score_company(hits: list[SignalHit], dm_fit: str, email_statuses: list[str], cfg: dict | None = None,
                  weight_overrides: dict[str, float] | None = None, lang: str | None = None) -> ScoreResult:
    cfg = cfg or load_scoring()
    lang = lang or os.getenv("SIGNAL_LANG") or cfg.get("language", "en")
    weights = {k: float(v["weight"]) for k, v in cfg["signals"].items()}
    weights.update(weight_overrides or {})
    res = ScoreResult()
    for h in hits:
        w = weights.get(h.name, 0.0)
        if w <= 0 or h.name not in cfg["signals"]:
            continue
        phrase = _phrase(cfg["signals"][h.name], h, lang)
        res.hits.append((h, w, phrase))
    res.hits.sort(key=lambda x: -x[1])
    res.reasons = [(p, w) for _, w, p in res.hits]
    total = sum(w for _, w, _ in res.hits)
    c = cfg["contact"]
    dm_pts = {"yes": c["decision_maker_yes"], "maybe": c["decision_maker_maybe"]}.get(dm_fit, 0)
    if dm_pts:
        res.reasons.append((f"decision maker found ({dm_fit})", dm_pts))
        total += dm_pts
    if email_statuses:
        best = max((c.get(f"email_{s}", 0) for s in email_statuses), default=0)
        if best:
            res.reasons.append(("deliverable-looking email", best))
            total += best
    res.score = round(min(100.0, total), 1)
    res.top_signal = res.hits[0][2] if res.hits else ""
    return res
