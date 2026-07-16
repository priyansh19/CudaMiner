"""96-hour orchestration loop for the Dubai AI Startup Scout.

Usage:
    python main.py            # run the full continuous loop (RUN_DURATION_HOURS)
    python main.py --dry-run  # one crawl pass, print contacts, no email, no loop
"""

import argparse
import logging
import os
import time
from datetime import datetime, timedelta

import config
from db import count_unsent_contacts, get_unsent_contacts, init_db
from graph import scout_all_sources
from notifier import send_digest_if_ready


def _setup_logging():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(config.LOG_PATH),
            logging.StreamHandler(),
        ],
    )


def dry_run():
    """One crawl pass; print what was found. No looping, no email."""
    logging.info("DRY RUN: one crawl pass, no email will be sent.")
    init_db()
    new_contacts = scout_all_sources()
    print(f"\n=== Dry run found {len(new_contacts)} new contact(s) ===")
    for c in new_contacts:
        dm = " [decision-maker]" if c.get("is_decision_maker") else ""
        print(
            f"  {c.get('name') or '-'} <{c['email']}> @ {c['company']} "
            f"| {c.get('title') or '-'}{dm} | {c['source_url']}"
        )
    pending = count_unsent_contacts()
    print(f"\n{pending} unsent contact(s) now in the DB ({config.DB_PATH}).")
    return new_contacts


def run_loop():
    init_db()
    end_time = datetime.now() + timedelta(hours=config.RUN_DURATION_HOURS)
    last_digest_time = datetime.now()
    logging.info("Starting scout. Will run until %s.", end_time)

    while datetime.now() < end_time:
        try:
            new_contacts = scout_all_sources()
            logging.info(
                "Crawl pass complete. %d new contacts found this pass.", len(new_contacts)
            )

            hours_since_digest = (datetime.now() - last_digest_time).total_seconds() / 3600
            force = hours_since_digest >= config.MAX_HOURS_BETWEEN_DIGESTS
            if send_digest_if_ready(force=force):
                last_digest_time = datetime.now()
        except Exception as exc:  # noqa: BLE001 - keep the long-running loop alive
            logging.error("Unhandled error in crawl loop: %s", exc)

        # Sleep in short slices so shutdown/duration checks stay responsive.
        wake_at = datetime.now() + timedelta(minutes=config.CRAWL_INTERVAL_MINUTES)
        while datetime.now() < wake_at and datetime.now() < end_time:
            time.sleep(min(30, config.CRAWL_INTERVAL_MINUTES * 60))

    logging.info("Run duration complete. Sending final digest of any remaining contacts.")
    send_digest_if_ready(force=True)


def main():
    parser = argparse.ArgumentParser(description="Dubai AI Startup Scout agent.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Do one crawl pass and print contacts instead of looping for 96h.",
    )
    args = parser.parse_args()

    _setup_logging()
    if args.dry_run:
        dry_run()
    else:
        run_loop()


if __name__ == "__main__":
    main()
