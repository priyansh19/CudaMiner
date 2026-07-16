"""Robots-aware fetching and email/link extraction.

Pure-ish helpers with no crawl-loop logic of their own — the loop lives in
``graph.py`` as a LangGraph graph. Keeping fetching separate makes it trivial
to monkeypatch in tests (no network required).
"""

import logging
import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

import config

logger = logging.getLogger("scout.scraper")

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

# Links containing these hints are crawled first — they tend to hold contacts.
PRIORITY_HINTS = ("team", "about", "career", "contact", "leadership", "founder", "people")

_robots_cache = {}


def is_blocked_domain(url):
    """True if the URL's host is on the BLOCKED_DOMAINS list (e.g. LinkedIn)."""
    host = urlparse(url).netloc.lower()
    return any(host == d or host.endswith("." + d) for d in config.BLOCKED_DOMAINS)


def allowed_by_robots(url):
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    if base not in _robots_cache:
        rp = RobotFileParser()
        rp.set_url(urljoin(base, "/robots.txt"))
        try:
            rp.read()
        except Exception:  # noqa: BLE001 - unreadable robots => be permissive
            _robots_cache[base] = None
        else:
            _robots_cache[base] = rp
    rp = _robots_cache[base]
    if rp is None:
        return True
    return rp.can_fetch(config.USER_AGENT, url)


def fetch(url):
    """Return page HTML, or None if blocked/disallowed/failed."""
    if is_blocked_domain(url):
        logger.info("Blocked domain, skipping: %s", url)
        return None
    if not allowed_by_robots(url):
        logger.info("Disallowed by robots.txt, skipping: %s", url)
        return None
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": config.USER_AGENT},
            timeout=config.REQUEST_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        return resp.text
    except requests.RequestException as exc:
        logger.warning("Failed to fetch %s: %s", url, exc)
        return None


def text_matches_keywords(text, keywords):
    text_low = text.lower()
    return any(k in text_low for k in keywords)


def heuristic_relevant(full_text):
    """Keyword-based relevance (fallback when MLX relevance is off)."""
    return (
        text_matches_keywords(full_text, config.AI_KEYWORDS)
        or text_matches_keywords(full_text, config.LOCATION_KEYWORDS)
    )


def nearest_title(page_text_lower, email):
    """Best-effort decision-maker title in a text window around the email."""
    idx = page_text_lower.find(email.lower())
    window = page_text_lower[max(0, idx - 120): idx + 120] if idx != -1 else ""
    for title in config.DECISION_MAKER_TITLES:
        if title in window:
            return title
    return ""


def context_window(page_text, email, size=300):
    """Raw (original-case) text around an email, for the LLM to read."""
    lower = page_text.lower()
    idx = lower.find(email.lower())
    if idx == -1:
        return page_text[:size]
    return page_text[max(0, idx - size): idx + size]


def extract_emails(soup, page_text):
    """Yield unique emails found on the page (mailto: links first, then plain text)."""
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].lower()
        if href.startswith("mailto:"):
            email = a["href"].split(":", 1)[1].split("?")[0].strip()
            if EMAIL_RE.fullmatch(email) and email not in seen:
                seen.add(email)
                yield email
    for email in EMAIL_RE.findall(page_text):
        if email not in seen:
            seen.add(email)
            yield email


def extract_links(soup, base_url, domain):
    """Same-domain links, priority-sorted (team/about/careers/contact first)."""
    candidates = []
    seen = set()
    for a in soup.find_all("a", href=True):
        link = urljoin(base_url, a["href"])
        parsed = urlparse(link)
        if parsed.scheme not in ("http", "https"):
            continue
        link = link.split("#")[0]
        if parsed.netloc == domain and link not in seen and not is_blocked_domain(link):
            seen.add(link)
            candidates.append(link)
    candidates.sort(key=lambda l: any(h in l.lower() for h in PRIORITY_HINTS), reverse=True)
    return candidates


def parse(html):
    """Return (soup, full_text) for a page's HTML."""
    soup = BeautifulSoup(html, "html.parser")
    full_text = soup.get_text(" ", strip=True)
    return soup, full_text
