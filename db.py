"""SQLite storage + dedup for scouted contacts.

Reads ``config.DB_PATH`` dynamically (not bound at import time) so tests can
point it at a temporary file.
"""

import sqlite3
from contextlib import contextmanager

import config


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS contacts (
                email TEXT PRIMARY KEY,
                company TEXT,
                name TEXT,
                title TEXT,
                is_decision_maker INTEGER DEFAULT 0,
                source_url TEXT,
                found_at TEXT DEFAULT CURRENT_TIMESTAMP,
                sent_in_digest INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS crawled_urls (
                url TEXT PRIMARY KEY,
                crawled_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)


@contextmanager
def get_conn():
    conn = sqlite3.connect(config.DB_PATH)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def add_contact(email, company="", name="", title="", source_url="", is_decision_maker=False):
    """Insert a contact. Returns True if newly inserted, False if it already existed."""
    with get_conn() as conn:
        cur = conn.execute("SELECT 1 FROM contacts WHERE email = ?", (email,))
        if cur.fetchone():
            return False
        conn.execute(
            "INSERT INTO contacts (email, company, name, title, is_decision_maker, source_url) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (email, company, name, title, 1 if is_decision_maker else 0, source_url),
        )
        return True


def get_unsent_contacts():
    """Unsent contacts, decision-makers first."""
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT email, company, name, title, source_url, is_decision_maker "
            "FROM contacts WHERE sent_in_digest = 0 "
            "ORDER BY is_decision_maker DESC, found_at ASC"
        )
        return cur.fetchall()


def count_unsent_contacts():
    with get_conn() as conn:
        cur = conn.execute("SELECT COUNT(*) FROM contacts WHERE sent_in_digest = 0")
        return cur.fetchone()[0]


def mark_sent(emails):
    with get_conn() as conn:
        conn.executemany(
            "UPDATE contacts SET sent_in_digest = 1 WHERE email = ?",
            [(e,) for e in emails],
        )


def already_crawled(url):
    with get_conn() as conn:
        cur = conn.execute("SELECT 1 FROM crawled_urls WHERE url = ?", (url,))
        return cur.fetchone() is not None


def mark_crawled(url):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO crawled_urls (url) VALUES (?)", (url,))
