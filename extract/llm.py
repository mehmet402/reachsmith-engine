"""Claude Haiku ile karar verici cikarimi (UCRETLI, varsayilan KAPALI).

Yalnizca kural tabanli cikarici (extract/decision_maker.py) isim bulamadiginda cagrilir.
Korumalar:
  - LLM_DECISION_MAKER=on (veya run.py --llm) ve ANTHROPIC_API_KEY yoksa hic calismaz
  - calisma basina en fazla MAX_LLM_CALLS_PER_RUN istek ve MAX_LLM_USD_PER_RUN dolar (tahmini; asilacaksa istek atilmaz)
  - modelin verdigi isim site metninde gecmiyorsa atilir (uydurma isim olmasin)
"""
from __future__ import annotations

import json
import logging
import os
import re

import config
from crawler.site import SiteData
from extract.decision_maker import DecisionMaker, clean_name

log = logging.getLogger(__name__)

SYSTEM = (
    "You read text scraped from a small US business's own website and identify the single best "
    "decision maker for a B2B service offer (owner, founder, president, CEO, managing partner, "
    "general manager or similar). Use only names that literally appear in the text. "
    "If no person with a leadership role is named, return empty strings and icp_fit \"no\"."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "first_name": {"type": "string"},
        "last_name": {"type": "string"},
        "title": {"type": "string"},
        "icp_fit": {"type": "string", "enum": ["yes", "maybe", "no"]},
        "reason": {"type": "string"},
    },
    "required": ["first_name", "last_name", "title", "icp_fit", "reason"],
    "additionalProperties": False,
}
PAGE_ORDER = {"team": 0, "about": 1, "home": 2, "contact": 3, "careers": 4}
OUT_TOKENS_EST = 200  # tahmin icin cikis token varsayimi (adaptive thinking dahil degil; gercek usage ile duzeltilir)


def build_page_text(site: SiteData, max_chars: int) -> str:
    """Ekip/hakkinda sayfalari once; toplam metin max_chars ile sinirli (maliyet tavani)."""
    parts, total = [], 0
    for p in sorted(site.pages, key=lambda p: PAGE_ORDER.get(p.kind, 9)):
        chunk = f"### {p.kind.upper()} PAGE ({p.url})\n{p.text}\n"
        if total + len(chunk) > max_chars:
            chunk = chunk[: max(0, max_chars - total)]
        if chunk:
            parts.append(chunk)
            total += len(chunk)
        if total >= max_chars:
            break
    return "\n".join(parts)


def _mentions(text: str, first: str, last: str) -> bool:
    low = text.lower()
    return bool(first) and bool(last) and first.lower() in low and last.lower() in low


class HaikuExtractor:
    service = "anthropic"

    def __init__(self, enabled: bool | None = None, client=None, model: str | None = None,
                 max_calls: int | None = None, max_usd: float | None = None, max_chars: int | None = None):
        self.model = model or config.LLM_MODEL
        self.max_calls = config.MAX_LLM_CALLS_PER_RUN if max_calls is None else max_calls
        self.max_usd = config.MAX_LLM_USD_PER_RUN if max_usd is None else max_usd
        self.max_chars = config.LLM_MAX_INPUT_CHARS if max_chars is None else max_chars
        want = config.LLM_DECISION_MAKER if enabled is None else enabled
        self._client = client
        self.enabled = bool(want) and (client is not None or bool(os.getenv("ANTHROPIC_API_KEY", "").strip()))
        self.calls = 0
        self.usd = 0.0
        self.input_tokens = 0
        self.output_tokens = 0
        self.skipped_budget = 0
        self.found = 0
        self.errors = 0

    # -- maliyet
    def price(self, tokens_in: int, tokens_out: int) -> float:
        return tokens_in / 1e6 * config.LLM_PRICE_IN_PER_MTOK + tokens_out / 1e6 * config.LLM_PRICE_OUT_PER_MTOK

    def estimate_call_usd(self, chars: int) -> float:
        return self.price(chars // 3 + 400, OUT_TOKENS_EST)  # ~3 karakter/token (temkinli)

    def estimate_run(self, companies: int) -> str:
        n = min(companies, self.max_calls)
        per = self.estimate_call_usd(self.max_chars)
        return (f"Haiku karar verici: isim bulunamayan firmalarda en fazla {n} istek x ~${per:.4f} "
                f"= en fazla ~${min(n * per, self.max_usd):.4f} (tavan ${self.max_usd:.2f}/calisma)")

    def can_spend(self, chars: int) -> bool:
        return self.calls < self.max_calls and self.usd + self.estimate_call_usd(chars) <= self.max_usd

    @property
    def client(self):
        if self._client is None:
            import anthropic  # yalnizca gercekten acikken yuklenir
            self._client = anthropic.Anthropic(max_retries=2, timeout=60.0)
        return self._client

    # -- cikarim
    def extract(self, site: SiteData) -> tuple[DecisionMaker | None, float]:
        """(karar verici ya da None, bu cagrinin dolar maliyeti)."""
        if not self.enabled or not site.ok or not site.pages:
            return None, 0.0
        text = build_page_text(site, self.max_chars)
        if len(text) < 200:
            return None, 0.0
        if not self.can_spend(len(text)):
            self.skipped_budget += 1
            return None, 0.0
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=SYSTEM,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": f"Website: {site.final_url or site.website}\n\n{text}"}],
            )
        except Exception as exc:  # ag/API hatasi: calismayi durdurma, kural tabanliyla devam
            self.errors += 1
            log.warning("Haiku cagrisi basarisiz: %s", exc)
            return None, 0.0
        self.calls += 1
        tin = getattr(resp.usage, "input_tokens", 0) or 0
        tout = getattr(resp.usage, "output_tokens", 0) or 0
        usd = self.price(tin, tout)
        self.input_tokens += tin
        self.output_tokens += tout
        self.usd += usd
        if getattr(resp, "stop_reason", "") in ("refusal", "max_tokens"):
            return None, usd
        raw = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
        try:
            data = json.loads(raw)
        except ValueError:
            self.errors += 1
            return None, usd
        first, last = str(data.get("first_name", "")).strip(), str(data.get("last_name", "")).strip()
        if not _mentions(text, first, last):
            return None, usd  # metinde gecmeyen isim: uydurma riski, kullanma
        cleaned = clean_name(f"{first} {last}")
        if not cleaned:
            return None, usd
        title = re.sub(r"\s+", " ", str(data.get("title", ""))).strip()[:120]
        fit = data.get("icp_fit") if data.get("icp_fit") in ("yes", "maybe", "no") else "maybe"
        self.found += 1
        return DecisionMaker(cleaned[0], cleaned[1], title, fit, str(data.get("reason", ""))[:300], "llm"), usd

    def summary(self) -> str:
        if not self.enabled:
            return ""
        return (f"Haiku: {self.calls} istek, {self.found} isim, {self.input_tokens}+{self.output_tokens} token, "
                f"${self.usd:.4f}" + (f", butce nedeniyle atlanan {self.skipped_budget}" if self.skipped_budget else "")
                + (f", hata {self.errors}" if self.errors else ""))
