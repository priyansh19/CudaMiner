"""Gmail digest sender (SMTP + App Password).

The digest goes ONLY to DIGEST_RECIPIENT (you). This tool never emails the
scraped contacts themselves.
"""

import html
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config
import db

logger = logging.getLogger("scout.notifier")


def _esc(value):
    return html.escape(str(value or "-"))


def build_digest_html(contacts, summary=None):
    """Render the digest. ``contacts`` rows are
    (email, company, name, title, source_url, is_decision_maker)."""
    summary_block = ""
    if summary:
        summary_block = (
            f'<p style="background:#f5f5f5;padding:10px;border-left:4px solid #888;">'
            f"<strong>Suggested priorities:</strong><br>{_esc(summary)}</p>"
        )

    rows = ""
    for email, company, name, title, source_url, is_dm in contacts:
        star = " ⭐" if is_dm else ""
        rows += f"""
        <tr>
            <td>{_esc(name)}{star}</td>
            <td>{_esc(email)}</td>
            <td>{_esc(company)}</td>
            <td>{_esc(title)}</td>
            <td><a href="{_esc(source_url)}">{_esc(source_url)}</a></td>
        </tr>"""

    return f"""
    <html><body>
    <h2>Dubai AI Startup Scout — {len(contacts)} new contacts</h2>
    {summary_block}
    <table border="1" cellpadding="6" cellspacing="0">
        <tr><th>Name</th><th>Email</th><th>Company/Domain</th><th>Title</th><th>Source</th></tr>
        {rows}
    </table>
    <p style="color:#888;font-size:12px;">⭐ = flagged as a likely decision-maker.
    Emails are heuristic — sanity-check before any outreach.</p>
    </body></html>
    """


def _maybe_summary(contacts):
    if not config.USE_MLX_DIGEST_SUMMARY:
        return None
    try:
        from mlx_client import MLXClient

        client = MLXClient()
        if not client.enabled:
            return None
        return client.summarize_digest(contacts)
    except Exception as exc:  # noqa: BLE001 - summary is best-effort only
        logger.warning("Digest summary failed: %s", exc)
        return None


def send_digest_if_ready(min_contacts=None, force=False):
    contacts = db.get_unsent_contacts()
    min_contacts = min_contacts if min_contacts is not None else config.MIN_CONTACTS_PER_DIGEST

    if not contacts:
        logger.info("No contacts to send.")
        return False
    if not force and len(contacts) < min_contacts:
        logger.info("Only %d unsent contacts, waiting for %d.", len(contacts), min_contacts)
        return False

    if not config.GMAIL_ADDRESS or not config.GMAIL_APP_PASSWORD:
        logger.error("GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set — cannot send email.")
        return False

    summary = _maybe_summary(contacts)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Dubai AI Startup Scout: {len(contacts)} contacts to reach out to"
    msg["From"] = config.GMAIL_ADDRESS
    msg["To"] = config.DIGEST_RECIPIENT
    msg.attach(MIMEText(build_digest_html(contacts, summary), "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            server.sendmail(
                config.GMAIL_ADDRESS, [config.DIGEST_RECIPIENT], msg.as_string()
            )
        db.mark_sent([c[0] for c in contacts])
        logger.info("Digest sent with %d contacts.", len(contacts))
        return True
    except Exception as exc:  # noqa: BLE001 - report and keep the loop alive
        logger.error("Failed to send digest email: %s", exc)
        return False
