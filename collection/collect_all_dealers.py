"""Visit every dealer, update exchange rates, label the listings, then back up.

Usage: python -m collection.collect_all_dealers
Exit code is 1 when anything needs attention; the log says what.
"""

import sys
from contextlib import closing
from datetime import datetime, timezone

import config
from database import backup, listings_db
from price_sources import ecb_exchange_rates
from price_sources.polite_http import Blocked, fetch
from price_sources.shopify_dealer_feed import read_catalog


def collect(db, dealers, fetch=fetch, log=print):
    """Visit each dealer. One failing dealer never stops the others."""
    all_ok = True
    for name in dealers:
        observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            products, complete, currency, note = read_catalog(name, fetch)
            counts = listings_db.record(db, name, observed_at, products, complete, currency, note)
            all_ok &= counts["status"] == "ok"
            log(f"{observed_at} {name} " + " ".join(f"{k}={v}" for k, v in counts.items())
                + (f" ({note})" if note else ""))
        except Exception as error:  # recorded, so a broken source is visible later
            all_ok = False
            status = "blocked" if isinstance(error, Blocked) else "error"
            listings_db.log_failure(db, name, observed_at, status, repr(error)[:300])
            log(f"{observed_at} {name} status={status} {error!r}")
    return all_ok


def update_exchange_rates(db_path):
    with closing(listings_db.connect(db_path)) as db:
        return f"rates up to {ecb_exchange_rates.update(db)}"


def label_new_listings(db_path):
    # imported here: these libraries are slow to load and collection does not need them
    from watch_matching.brand_and_model_extractor import load_reference
    from watch_matching.label_collected_listings import label_listings

    with closing(listings_db.connect(db_path)) as db:
        return f"{label_listings(db, load_reference(config.REFERENCE_WATCHES_CSV))} listings"


# run after collection, before the backup; each may fail without stopping the others
AFTER_COLLECTION = (("exchange rates", update_exchange_rates), ("labeling", label_new_listings))


def run(db_path, dealers, backup_folder, fetch=fetch, log=print, steps=()):
    """Collect, post-process, back up, and report problems. Returns an exit code."""
    problems = []
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(listings_db.connect(db_path)) as db:
            before = listings_db.last_run_id(db)
            collect(db, dealers, fetch=fetch, log=log)
            problems = [f"{store}: {status}" for store, status in listings_db.failed_runs_after(db, before)]
        for name, step in steps:
            try:
                log(f"{name}: {step(db_path)}")
            except Exception as error:
                problems.append(f"{name} failed: {error}")
        try:
            log(f"backup {backup.make_backup(db_path, backup_folder)}")
        except Exception as error:
            problems.append(f"backup failed: {error}")
    except Exception as error:  # a crash must be visible, not only an exit code
        problems.append(f"collector crashed: {error!r}")
    for problem in problems:
        log(f"PROBLEM {problem}")
    return 1 if problems else 0


def main():
    config.COLLECTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with config.COLLECTION_LOG_PATH.open("a", encoding="utf-8") as log_file:

        def log(line):
            log_file.write(line + "\n")
            log_file.flush()
            print(line, flush=True)

        return run(config.LISTINGS_DB_PATH, config.DEALER_WEBSITES, backup.backup_dir(),
                   log=log, steps=AFTER_COLLECTION)


if __name__ == "__main__":
    sys.exit(main())
