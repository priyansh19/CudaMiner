"""LangGraph state for a single-domain crawl loop.

Each node returns the full updated collections (overwrite/last-value-wins
semantics), so no custom reducers are needed. Cross-run durability lives in
SQLite (``crawled_urls`` + ``contacts``), not in this in-memory state.
"""

from __future__ import annotations

from typing import TypedDict


class CrawlState(TypedDict):
    """State carried through one domain's crawl loop.

    Attributes:
        domain: Host being crawled; links off this host are not followed.
        frontier: Same-domain URLs still to visit (priority-ordered).
        pages_crawled: Pages actually fetched so far this run.
        max_pages: Per-domain fetch cap.
        contacts: Accumulated contact records discovered this run.
        emails_seen: Emails already recorded this run (dedup within the domain).
    """

    domain: str
    frontier: list[str]
    pages_crawled: int
    max_pages: int
    contacts: list[dict]
    emails_seen: set[str]
