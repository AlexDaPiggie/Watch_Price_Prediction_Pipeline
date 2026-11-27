"""Compressed daily copies of the database.

Usage: python -m pipeline.backup           make a backup now
       python -m pipeline.backup --check   restore the newest one and verify it

Backups go to data/backups unless data/collector/settings.json names another
folder: {"backup_dir": "D:/somewhere"}. A folder on the same disk does not
protect against losing the disk.
"""

import gzip
import json
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "collector" / "snapshots.db"
SETTINGS_PATH = DB_PATH.with_name("settings.json")
DEFAULT_DIR = ROOT / "data" / "backups"
KEEP_DAILY = 7
KEEP_MONTHLY = 6
NAME = re.compile(r"snapshots-(\d{4}-\d{2}-\d{2})\.db\.gz$")


def backup_dir(settings_path=SETTINGS_PATH):
    if settings_path.exists():
        folder = json.loads(settings_path.read_text(encoding="utf-8")).get("backup_dir")
        if folder:
            return Path(folder)
    return DEFAULT_DIR


def _verify(path):
    """Return the listing count, or raise if the database is damaged or empty."""
    with closing(sqlite3.connect(path)) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"database damaged: {result}")
        count = db.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    if not count:
        # never let an emptied database push good backups out of rotation
        raise RuntimeError("database has no listings")
    return count


def make_backup(db_path, folder, today=None):
    """Write a verified, compressed copy and drop old ones. Returns its path."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"snapshots-{(today or date.today()).isoformat()}.db.gz"
    with tempfile.TemporaryDirectory() as work:
        copy = Path(work) / "copy.db"
        # the backup API gives a consistent copy even while the database is in use
        with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(copy)) as dest:
            source.backup(dest)
        _verify(copy)
        partial = target.with_suffix(".tmp")
        with copy.open("rb") as raw, gzip.open(partial, "wb") as packed:
            shutil.copyfileobj(raw, packed)
        partial.replace(target)
    prune(folder)
    return target


def prune(folder):
    """Keep the newest days, plus the newest copy of each recent month."""
    files = sorted((p for p in folder.iterdir() if NAME.match(p.name)), reverse=True)
    months = {}
    for path in files:
        months.setdefault(NAME.match(path.name)[1][:7], path)
    keep = set(files[:KEEP_DAILY]) | set(list(months.values())[:KEEP_MONTHLY])
    for path in files:
        if path not in keep:
            path.unlink()


def check_backup(path):
    """Unpack a backup and verify it. Returns the listing count."""
    with tempfile.TemporaryDirectory() as work:
        restored = Path(work) / "restored.db"
        with gzip.open(path, "rb") as packed, restored.open("wb") as raw:
            shutil.copyfileobj(packed, raw)
        return _verify(restored)


def main():
    folder = backup_dir()
    if "--check" in sys.argv:
        newest = max(p for p in folder.iterdir() if NAME.match(p.name))
        print(f"{newest}: restores fine, {check_backup(newest)} listings")
    else:
        target = make_backup(DB_PATH, folder)
        print(f"{target} ({target.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
