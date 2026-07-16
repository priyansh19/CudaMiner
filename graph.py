"""The cyclic crawl graph plus the orchestration helpers built on top of it.

    START -> crawl_page -> (should_continue?) --"crawl"--> crawl_page  (loop)
                                               --"end"----> END

``crawl_domain`` runs the graph for one seed; ``scout_all_sources`` runs it
across every configured seed and persists newly-found contacts to SQLite.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph

import config
import db
from nodes import crawl_page, should_continue
from state import CrawlState

logger = logging.getLogger("scout.graph")

_compiled = None


def build_crawl_graph():
    """Build and compile the per-domain crawl loop."""
    builder = StateGraph(CrawlState)
    builder.add_node("crawl", crawl_page)
    builder.add_edge(START, "crawl")
    builder.add_conditional_edges(
        "crawl", should_continue, {"crawl": "crawl", "end": END}
    )
    return builder.compile()


def _get_graph():
    global _compiled
    if _compiled is None:
        _compiled = build_crawl_graph()
    return _compiled


def crawl_domain(seed_url, max_pages=None):
    """Crawl one domain via the graph and return the contacts found this run."""
    max_pages = max_pages or config.MAX_PAGES_PER_DOMAIN
    initial: CrawlState = {
        "domain": urlparse(seed_url).netloc,
        "frontier": [seed_url],
        "pages_crawled": 0,
        "max_pages": max_pages,
        "contacts": [],
        "emails_seen": set(),
    }
    # One fetched page == one super-step; give generous headroom over max_pages.
    final = _get_graph().invoke(
        initial, config={"recursion_limit": max_pages * 3 + 20}
    )
    return final["contacts"]


def scout_all_sources():
    """Crawl every seed source, store new contacts in the DB, return the new ones."""
    new_contacts = []
    for source in config.SEED_SOURCES:
        logger.info("Crawling seed source: %s", source)
        try:
            contacts = crawl_domain(source)
        except Exception as exc:  # noqa: BLE001 - never let one bad domain kill the pass
            logger.error("Error crawling %s: %s", source, exc)
            continue
        for c in contacts:
            is_new = db.add_contact(
                email=c["email"],
                company=c["company"],
                name=c.get("name", ""),
                title=c.get("title", ""),
                source_url=c["source_url"],
                is_decision_maker=c.get("is_decision_maker", False),
            )
            if is_new:
                new_contacts.append(c)
    return new_contacts
