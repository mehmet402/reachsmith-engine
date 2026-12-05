"""Merkezi ayarlar. Tum anahtarlar .env'den okunur, koda yazilmaz."""
import os

from dotenv import load_dotenv

load_dotenv()


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
MILLIONVERIFIER_API_KEY = os.getenv("MILLIONVERIFIER_API_KEY", "").strip()
REOON_API_KEY = os.getenv("REOON_API_KEY", "").strip()
ZEROBOUNCE_API_KEY = os.getenv("ZEROBOUNCE_API_KEY", "").strip()
VERIFIER = os.getenv("VERIFIER", "auto").strip().lower()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///reachsmith.db")
USER_AGENT = os.getenv(
    "USER_AGENT", "ReachsmithLeadEngine/0.1 (B2B lead research; respects robots.txt)"
)
CRAWL_DELAY_SECONDS = _f("CRAWL_DELAY_SECONDS", 1.5)
HTTP_TIMEOUT_SECONDS = _f("HTTP_TIMEOUT_SECONDS", 10)

# Yaklasik birim maliyetler (USD). Fiyatlar degisebilir; guncel fiyatla karsilastirip ayarla.
COST_PLACES_TEXT_SEARCH_REQUEST = _f("COST_PLACES_TEXT_SEARCH_REQUEST", 0.035)
COST_VERIFY = {
    "free": 0.0,
    "millionverifier": _f("COST_VERIFY_MILLIONVERIFIER", 0.0004),
    "reoon": _f("COST_VERIFY_REOON", 0.0005),
    "zerobounce": _f("COST_VERIFY_ZEROBOUNCE", 0.008),
}
