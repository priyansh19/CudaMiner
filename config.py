"""
Config for the Dubai AI Startup Scout agent.

All values can be overridden via environment variables (handy inside Docker).
Edit SEED_SOURCES and the keyword lists to your liking.
"""

import os


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# How long the agent should run (hours). 4 days = 96 hours.
RUN_DURATION_HOURS = _env_int("RUN_DURATION_HOURS", 96)

# How often to crawl the seed list (minutes). Being polite > being fast.
CRAWL_INTERVAL_MINUTES = _env_int("CRAWL_INTERVAL_MINUTES", 120)

# Minimum number of NEW unique contacts to accumulate before sending a digest email.
MIN_CONTACTS_PER_DIGEST = _env_int("MIN_CONTACTS_PER_DIGEST", 10)

# Also force-send a digest at least once every N hours even if under the minimum,
# so you're not waiting the full 4 days for a first result.
MAX_HOURS_BETWEEN_DIGESTS = _env_int("MAX_HOURS_BETWEEN_DIGESTS", 24)

# --- Legitimate, ToS-friendly sources only ---
# Do NOT point this at LinkedIn, Crunchbase-behind-login, or anything requiring
# auth/scraping-prohibited ToS. Use public company sites, directories, and listings.
SEED_SOURCES = [
    "https://dic.ae/",  # Dubai Internet City directory
    "https://www.dubaifuture.ae/",
    "https://wamda.com/",  # MENA startup news/directory
    "https://www.magnitt.com/",  # MENA startup data (public pages only)
    # Add specific AI startup company websites / career pages here as you find them, e.g.:
    # "https://examplestartup.ai/careers",
    # "https://examplestartup.ai/team",
]

# Domains that must never be crawled, regardless of how they were discovered.
# LinkedIn is excluded by design (ToS prohibits scraping).
BLOCKED_DOMAINS = [
    "linkedin.com",
    "www.linkedin.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
]

# Keywords used to decide if a crawled page/company is "AI" and "Dubai/UAE" relevant
AI_KEYWORDS = ["artificial intelligence", " ai ", "machine learning", "genai",
               "generative ai", "llm", "agentic"]
LOCATION_KEYWORDS = ["dubai", "uae", "united arab emirates", "difc", "dic"]

# Job titles that indicate a decision-maker (used to prioritize found emails/names)
DECISION_MAKER_TITLES = [
    "ceo", "founder", "co-founder", "cto", "head of ai", "head of product",
    "vp engineering", "vp of ai", "chief technology officer", "chief executive",
    "director of ai", "hiring manager", "talent acquisition"
]

# Crawl politeness
REQUEST_TIMEOUT_SECONDS = _env_int("REQUEST_TIMEOUT_SECONDS", 15)
DELAY_BETWEEN_REQUESTS_SECONDS = _env_int("DELAY_BETWEEN_REQUESTS_SECONDS", 3)
USER_AGENT = os.environ.get(
    "USER_AGENT",
    "DubaiAIStartupScout/1.0 (+contact: your_email@example.com)",
)
MAX_PAGES_PER_DOMAIN = _env_int("MAX_PAGES_PER_DOMAIN", 25)

# --- Local MLX model server (runs NATIVELY on the Mac Mini) ---
# IMPORTANT: MLX cannot run inside a Docker container on macOS (the container's
# Linux VM has no access to Apple Silicon's Metal GPU). Serve the model on the
# host with e.g. `mlx_lm.server`, and point the container at it via
# host.docker.internal. Leave MLX_BASE_URL empty to disable the LLM entirely and
# fall back to pure regex/keyword heuristics (the app runs fine either way).
MLX_BASE_URL = os.environ.get("MLX_BASE_URL", "").rstrip("/")  # e.g. http://host.docker.internal:8080/v1
MLX_MODEL = os.environ.get("MLX_MODEL", "mlx-community/Qwen2.5-7B-Instruct-4bit")
MLX_API_KEY = os.environ.get("MLX_API_KEY", "mlx-local")  # mlx_lm.server ignores this
MLX_TIMEOUT_SECONDS = _env_int("MLX_TIMEOUT_SECONDS", 60)

# Which MLX-powered enhancements to use (only take effect when MLX_BASE_URL is set).
USE_MLX_ENRICHMENT = _env_bool("USE_MLX_ENRICHMENT", True)       # extract name/title/decision-maker
USE_MLX_RELEVANCE = _env_bool("USE_MLX_RELEVANCE", False)        # classify AI+Dubai relevance
USE_MLX_DIGEST_SUMMARY = _env_bool("USE_MLX_DIGEST_SUMMARY", True)  # summarise digest

# --- Gmail sending (SMTP with App Password — simplest to set up) ---
# 1. Enable 2FA on your Gmail account
# 2. Create an App Password: https://myaccount.google.com/apppasswords
# 3. Set these as environment variables (do NOT hardcode secrets in this file):
#    export GMAIL_ADDRESS="you@gmail.com"
#    export GMAIL_APP_PASSWORD="xxxx xxxx xxxx xxxx"
#    export DIGEST_RECIPIENT="you@gmail.com"
GMAIL_ADDRESS = os.environ.get("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")
DIGEST_RECIPIENT = os.environ.get("DIGEST_RECIPIENT", GMAIL_ADDRESS)

# Where to keep the SQLite DB + log. In Docker this points at a mounted volume
# (DATA_DIR=/app/data) so contacts survive container restarts.
DATA_DIR = os.environ.get("DATA_DIR", ".")
DB_PATH = os.path.join(DATA_DIR, "scout_contacts.db")
LOG_PATH = os.path.join(DATA_DIR, "scout.log")
