"""Offline tests for the scout.

`scraper.fetch` is monkeypatched with a tiny in-memory site, so nothing here
touches the network, SMTP, or an MLX server.
"""

import pytest

import config
import db
import notifier
import scraper
from graph import scout_all_sources

# A tiny fake site: home -> team, contact. Emails live on team/contact pages.
FAKE_SITE = {
    "https://startup.test/": (
        "<html><body>"
        "<p>We are an artificial intelligence startup based in Dubai, UAE.</p>"
        "<a href='/team'>Team</a> <a href='/contact'>Contact</a>"
        "</body></html>"
    ),
    "https://startup.test/team": (
        "<html><body><p>John Doe, CEO. Reach him at john@startup.test</p></body></html>"
    ),
    "https://startup.test/contact": (
        "<html><body><p>General enquiries: info@startup.test</p></body></html>"
    ),
}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    """Point the app at a temp DB, disable delays, and stub the network."""
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "DELAY_BETWEEN_REQUESTS_SECONDS", 0)
    monkeypatch.setattr(config, "SEED_SOURCES", ["https://startup.test/"])
    monkeypatch.setattr(config, "MAX_PAGES_PER_DOMAIN", 10)
    monkeypatch.setattr(scraper, "fetch", lambda url: FAKE_SITE.get(url))
    scraper._robots_cache.clear()
    db.init_db()
    yield


def test_crawl_finds_and_stores_contacts():
    new_contacts = scout_all_sources()
    emails = {c["email"] for c in new_contacts}
    assert emails == {"john@startup.test", "info@startup.test"}
    # Persisted in the DB.
    assert db.count_unsent_contacts() == 2


def test_decision_maker_detected_via_heuristic():
    scout_all_sources()
    rows = {r[0]: r for r in db.get_unsent_contacts()}
    # (email, company, name, title, source_url, is_decision_maker)
    assert "ceo" in (rows["john@startup.test"][3] or "").lower()
    assert rows["john@startup.test"][5] == 1  # decision-maker flag set
    assert rows["info@startup.test"][5] == 0


def test_company_is_domain():
    scout_all_sources()
    rows = {r[0]: r for r in db.get_unsent_contacts()}
    assert rows["john@startup.test"][1] == "startup.test"


def test_dedup_across_passes():
    assert len(scout_all_sources()) == 2
    # Second pass: URLs already crawled + emails already stored => nothing new.
    assert scout_all_sources() == []
    assert db.count_unsent_contacts() == 2


def test_blocked_domains_excluded():
    assert scraper.is_blocked_domain("https://www.linkedin.com/in/someone")
    assert scraper.is_blocked_domain("https://linkedin.com/company/x")
    assert not scraper.is_blocked_domain("https://startup.test/team")


def test_digest_html_builds_with_decision_maker_star():
    scout_all_sources()
    rows = db.get_unsent_contacts()
    html = notifier.build_digest_html(rows, summary="Prioritise John (CEO).")
    assert "john@startup.test" in html
    assert "info@startup.test" in html
    assert "⭐" in html  # decision-maker marker
    assert "Prioritise John" in html


def test_send_digest_requires_credentials(monkeypatch):
    scout_all_sources()
    monkeypatch.setattr(config, "GMAIL_ADDRESS", "")
    monkeypatch.setattr(config, "GMAIL_APP_PASSWORD", "")
    # No creds -> refuses to send, leaves contacts unsent.
    assert notifier.send_digest_if_ready(force=True) is False
    assert db.count_unsent_contacts() == 2


def test_send_digest_success_marks_sent(monkeypatch):
    scout_all_sources()

    class _FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, *a):
            pass

        def sendmail(self, *a):
            pass

    monkeypatch.setattr(config, "GMAIL_ADDRESS", "me@gmail.com")
    monkeypatch.setattr(config, "GMAIL_APP_PASSWORD", "app pass word")
    monkeypatch.setattr(config, "DIGEST_RECIPIENT", "me@gmail.com")
    monkeypatch.setattr(config, "USE_MLX_DIGEST_SUMMARY", False)
    monkeypatch.setattr(notifier.smtplib, "SMTP_SSL", _FakeSMTP)

    assert notifier.send_digest_if_ready(force=True) is True
    assert db.count_unsent_contacts() == 0
