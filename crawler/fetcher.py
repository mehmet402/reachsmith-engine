"""Nazik HTTP istemcisi: robots.txt'ye uyar, host basina bekler, timeout ve boyut siniri."""
from __future__ import annotations

import logging
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

import config

log = logging.getLogger(__name__)
MAX_BYTES = 1_500_000
# Bot/captcha sayfasi isaretleri. Bunlari ASLA asmaya calismayiz; yalnizca nedeni kaydederiz.
CHALLENGE_MARKERS = ("sgcaptcha", "cf-chl", "challenge-platform", "just a moment...", "attention required!",
                     "captcha-delivery", "_incapsula_resource")
# Bu hatalarda ayni sitenin baska bir adres varyanti (www / http) denenebilir
RETRYABLE = ("conn", "ssl", "status:404", "status:5xx")  # timeout: yavas, tekrar denenmez


class PoliteFetcher:
    def __init__(
        self,
        session: requests.Session | None = None,
        delay: float | None = None,
        timeout: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.session = session or requests.Session()
        self.delay = config.CRAWL_DELAY_SECONDS if delay is None else delay
        self.timeout = config.HTTP_TIMEOUT_SECONDS if timeout is None else timeout
        self.ua = user_agent or config.USER_AGENT
        self.session.headers["User-Agent"] = self.ua
        self.session.headers["Accept"] = "text/html,application/xhtml+xml"
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}
        self.blocked_by_robots = 0
        self.last_error = ""  # son get() neden None dondu: robots|captcha|status:403|conn|ssl|timeout|not_html...

    def _sleep_for(self, host: str) -> None:
        wait = self.delay - (time.monotonic() - self._last_hit.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def _robots_for(self, url: str) -> RobotFileParser | None:
        """None = robots.txt yok/okunamadi -> serbest. Disallow-all parser = yasak."""
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp: RobotFileParser | None = None
        self._sleep_for(p.netloc)
        try:
            r = self.session.get(origin + "/robots.txt", timeout=self.timeout)
            if r.status_code == 200:
                rp = RobotFileParser()
                rp.parse(r.text.splitlines())
            elif r.status_code >= 500:  # sunucu sorunlu: temkinli ol
                rp = RobotFileParser()
                rp.parse(["User-agent: *", "Disallow: /"])
        except requests.RequestException:
            rp = None
        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> bool:
        rp = self._robots_for(url)
        return True if rp is None else rp.can_fetch(self.ua, url)

    def get(self, url: str) -> requests.Response | None:
        """HTML sayfayi getirir; yasak/hata/HTML-degil ise None."""
        self.last_error = ""
        if not self.allowed(url):
            self.blocked_by_robots += 1
            self.last_error = "robots"
            log.info("robots.txt engelledi: %s", url)
            return None
        self._sleep_for(urlparse(url).netloc)
        try:
            r = self.session.get(url, timeout=self.timeout, stream=True, allow_redirects=True)
            ctype = r.headers.get("Content-Type", "")
            if r.status_code != 200 and not (r.status_code == 202 and "html" in ctype):
                self.last_error = "status:5xx" if r.status_code >= 500 else f"status:{r.status_code}"
                r.close()
                return None
            if "html" not in ctype and ctype:
                self.last_error = "not_html"
                r.close()
                return None
            content = r.raw.read(MAX_BYTES, decode_content=True) if hasattr(r, "raw") and r.raw else r.content
            r._content = content  # type: ignore[attr-defined]
            r._content_consumed = True  # type: ignore[attr-defined]
            if is_challenge(r.status_code, content):
                self.last_error = "captcha"
                return None
            if r.status_code != 200:
                self.last_error = f"status:{r.status_code}"
                return None
            return r
        except requests.exceptions.SSLError as exc:
            self.last_error = "ssl"
            log.info("SSL hatasi %s: %s", url, exc)
        except requests.Timeout as exc:
            self.last_error = "timeout"
            log.info("Zaman asimi %s: %s", url, exc)
        except requests.RequestException as exc:
            self.last_error = "conn"
            log.info("Getirilemedi %s: %s", url, exc)
        return None


def is_challenge(status: int, content: bytes | str) -> bool:
    """Bot dogrulama / captcha sayfasi mi? (kisa 202 sayfalari ve bilinen isaretler)"""
    head = (content[:4000].decode("utf-8", "replace") if isinstance(content, bytes) else content[:4000]).lower()
    return any(m in head for m in CHALLENGE_MARKERS) or (status == 202 and len(content) < 2000)
