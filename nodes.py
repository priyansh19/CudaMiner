"""LangGraph nodes: the crawl-loop body and its exit condition.

``crawl_page`` fetches exactly one page per super-step (skipping over
already-crawled / blocked URLs in-place so they don't burn recursion budget),
extracts contacts, optionally enriches them via the local MLX model, and
enqueues same-domain links when the page looks relevant.
"""

from __future__ import annotations

import logging
import time

import config
import db
import scraper
from mlx_client import MLXClient
from state import CrawlState

logger = logging.getLogger("scout.nodes")

# One shared MLX client for the process. Disabled automatically when
# MLX_BASE_URL is unset, in which case every call falls back to heuristics.
mlx = MLXClient()


def _build_contact(email, domain, source_url, soup_text, page_text_lower):
    """Assemble a contact record, using MLX enrichment when available."""
    name, title, is_dm = "", "", False

    if config.USE_MLX_ENRICHMENT and mlx.enabled:
        info = mlx.extract_contact(email, scraper.context_window(soup_text, email))
        name = info.get("name", "")
        title = info.get("title", "")
        is_dm = info.get("is_decision_maker", False)

    # Heuristic backfill (also the sole path when MLX is off / unreachable).
    if not title:
        title = scraper.nearest_title(page_text_lower, email)
    if not is_dm and title:
        is_dm = any(t in title.lower() for t in config.DECISION_MAKER_TITLES)

    return {
        "email": email,
        "company": domain,
        "name": name,
        "title": title,
        "is_decision_maker": is_dm,
        "source_url": source_url,
    }


def crawl_page(state: CrawlState) -> dict:
    """Fetch one page, extract contacts, and enqueue links. Returns a partial update."""
    frontier = list(state["frontier"])
    contacts = list(state["contacts"])
    emails_seen = set(state["emails_seen"])
    domain = state["domain"]
    pages_crawled = state["pages_crawled"]

    # Skip past URLs we've already crawled (in a previous run) or that are blocked.
    url = None
    while frontier:
        candidate = frontier.pop(0)
        if scraper.is_blocked_domain(candidate) or db.already_crawled(candidate):
            continue
        url = candidate
        break

    if url is None:
        return {"frontier": []}

    html = scraper.fetch(url)
    db.mark_crawled(url)
    pages_crawled += 1
    time.sleep(config.DELAY_BETWEEN_REQUESTS_SECONDS)  # politeness

    if not html:
        return {"frontier": frontier, "pages_crawled": pages_crawled}

    soup, full_text = scraper.parse(html)
    page_text_lower = full_text.lower()

    # Relevance: MLX if enabled, else keyword heuristic. Gates link expansion only;
    # emails are always harvested from a page we did fetch.
    relevant = None
    if config.USE_MLX_RELEVANCE and mlx.enabled:
        relevant = mlx.is_relevant(full_text)
    if relevant is None:
        relevant = scraper.heuristic_relevant(full_text)

    for email in scraper.extract_emails(soup, full_text):
        if email in emails_seen:
            continue
        emails_seen.add(email)
        contacts.append(_build_contact(email, domain, url, full_text, page_text_lower))

    if relevant:
        for link in scraper.extract_links(soup, url, domain):
            if link not in frontier and not db.already_crawled(link):
                frontier.append(link)

    logger.info(
        "crawled %s (page %d/%d, %d contacts so far)",
        url, pages_crawled, state["max_pages"], len(contacts),
    )
    return {
        "frontier": frontier,
        "pages_crawled": pages_crawled,
        "contacts": contacts,
        "emails_seen": emails_seen,
    }


def should_continue(state: CrawlState) -> str:
    """Loop control: keep crawling until the frontier empties or the cap is hit."""
    if not state["frontier"]:
        return "end"
    if state["pages_crawled"] >= state["max_pages"]:
        return "end"
    return "crawl"
