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
VERIFIER = os.getenv("VERIFIER", "auto").strip().lower()  # reoon|millionverifier|zerobounce|free|none|auto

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
    "reoon": _f("COST_VERIFY_REOON", 0.0),
    "zerobounce": _f("COST_VERIFY_ZEROBOUNCE", 0.008),
}


def _i(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# --- Maliyet korumalari (varsayilanlar bilerek dusuk) ---
MAX_PLACES_REQUESTS_PER_RUN = _i("MAX_PLACES_REQUESTS_PER_RUN", 10)
MAX_VERIFICATIONS_PER_RUN = _i("MAX_VERIFICATIONS_PER_RUN", 20)
QUOTA_WARN_RATIO = _f("QUOTA_WARN_RATIO", 0.8)
# Sert aylik/gunluk ust sinirlar (0 = sinirsiz). Ucretsiz plan limitleri; saglayicidan dogrula.
MONTHLY_LIMITS = {
    "google_places": _i("PLACES_MONTHLY_LIMIT", 1000),   # Text Search Enterprise ucretsiz kota: 1000/ay
    "reoon": _i("REOON_MONTHLY_LIMIT", 600),             # Reoon ucretsiz plan: ~600 kredi/ay (dogrula)
}
DAILY_LIMITS = {"reoon": _i("REOON_DAILY_LIMIT", 100)}   # varsayim; .env ile degistir (0 = sinirsiz)
MONTHLY_LIMITS = {k: v for k, v in MONTHLY_LIMITS.items() if v > 0}
DAILY_LIMITS = {k: v for k, v in DAILY_LIMITS.items() if v > 0}
FREE_MONTHLY_QUOTA = {"google_places": _i("PLACES_FREE_MONTHLY", 1000)}
UNIT_PRICE = {  # ucretsiz kotadan sonraki birim fiyat (USD)
    "google_places": COST_PLACES_TEXT_SEARCH_REQUEST,
    "reoon": _f("COST_VERIFY_REOON", 0.0),
    "millionverifier": COST_VERIFY["millionverifier"],
    "zerobounce": COST_VERIFY["zerobounce"],
}
REOON_MODE = os.getenv("REOON_MODE", "power").strip().lower()  # quick | power (power: catch-all tespiti)
CACHE_TTL_DAYS = _i("CACHE_TTL_DAYS", 30)
PLACES_CACHE_TTL_DAYS = _i("PLACES_CACHE_TTL_DAYS", 7)

INSTANTLY_API_KEY = os.getenv("INSTANTLY_API_KEY", "").strip()

# --- Haiku ile karar verici (UCRETLI, varsayilan KAPALI) ---
# Yalnizca kural tabanli cikarici isim bulamadiginda ve LLM_DECISION_MAKER=on (veya --llm) ise calisir.
# Kimlik bilgisi: ANTHROPIC_API_KEY (yoksa modul kapali kalir).
LLM_DECISION_MAKER = os.getenv("LLM_DECISION_MAKER", "off").strip().lower() in ("1", "on", "true", "yes")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5").strip()
LLM_PRICE_IN_PER_MTOK = _f("LLM_PRICE_IN_PER_MTOK", 0.10)    # Haiku 5.5 giris $/1M token
LLM_PRICE_OUT_PER_MTOK = _f("LLM_PRICE_OUT_PER_MTOK", 0.50)  # Haiku 5.5 cikis $/1M token
MAX_LLM_CALLS_PER_RUN = _i("MAX_LLM_CALLS_PER_RUN", 20)
MAX_LLM_USD_PER_RUN = _f("MAX_LLM_USD_PER_RUN", 0.05)        # sert harcama tavani (calisma basina)
LLM_MAX_INPUT_CHARS = _i("LLM_MAX_INPUT_CHARS", 12000)        # modele gonderilen site metni ust siniri
