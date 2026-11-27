import json
from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline import alert, backup
from pipeline import store as database
from pipeline.collect import problems_since, run


def make_db(path, ids=(1, 2)):
    db = database.connect(path)
    products = [{"id": i, "title": f"Watch {i}", "variants": [{"available": True, "price": "10"}]}
                for i in ids]
    database.record(db, "shop", "2026-11-01T12:00:00+00:00", products, True)
    db.close()


def working_site(url):
    if url.endswith(("robots.txt", "meta.json")):
        return ("" if url.endswith("robots.txt") else "{}"), url
    product = {"id": 1, "title": "W", "variants": [{"available": True, "price": "10"}]}
    return json.dumps({"products": [product]}), url


def broken_site(url):
    raise OSError("no network")


def test_backup_restores_the_data(tmp_path):
    make_db(tmp_path / "a.db")
    target = backup.make_backup(tmp_path / "a.db", tmp_path / "out", date(2026, 11, 1))
    assert target.name == "snapshots-2026-11-01.db.gz"
    assert backup.check_backup(target) == 2


def test_empty_database_never_replaces_a_backup(tmp_path):
    make_db(tmp_path / "a.db")
    good = backup.make_backup(tmp_path / "a.db", tmp_path / "out", date(2026, 11, 1))
    database.connect(tmp_path / "empty.db").close()
    with pytest.raises(RuntimeError):
        backup.make_backup(tmp_path / "empty.db", tmp_path / "out", date(2026, 11, 1))
    assert backup.check_backup(good) == 2


def test_old_backups_are_thinned_to_days_and_months(tmp_path):
    days = [date(2026, 1, 1) + timedelta(n) for n in range(300)]
    for day in days:
        (tmp_path / f"snapshots-{day}.db.gz").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("keep me")
    backup.prune(tmp_path)
    left = sorted(p.name[10:20] for p in tmp_path.glob("snapshots-*"))
    assert left[-7:] == [str(d) for d in days[-7:]]
    # newest copy of each of the 6 latest months; October is among the daily ones
    assert left[:-7] == ["2026-05-31", "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30"]
    assert (tmp_path / "notes.txt").exists()


def test_good_run_backs_up_and_reports_nothing(tmp_path):
    seen = []
    code = run(tmp_path / "a.db", ["shop"], tmp_path / "out", fetch=working_site,
               log=lambda line: None, notify=seen.append)
    assert (code, seen) == (0, [[]])
    assert len(list((tmp_path / "out").glob("*.gz"))) == 1


def test_failed_store_and_empty_backup_are_both_reported(tmp_path):
    seen = []
    code = run(tmp_path / "a.db", ["shop"], tmp_path / "out", fetch=broken_site,
               log=lambda line: None, notify=seen.append)
    assert code == 1
    assert seen[0][0] == "shop: error"
    assert seen[0][1].startswith("backup failed")


def test_crash_is_reported(tmp_path):
    (tmp_path / "a.db").write_text("this is not a database, and long enough to be read")
    seen = []
    assert run(tmp_path / "a.db", [], tmp_path / "out", log=lambda line: None,
               notify=seen.append) == 1
    assert seen[0][0].startswith("collector crashed")


def test_missed_days_are_noticed(tmp_path):
    make_db(tmp_path / "a.db")
    db = database.connect(tmp_path / "a.db")
    soon = datetime(2026, 11, 2, 12, tzinfo=timezone.utc)
    assert problems_since(db, 1, soon) == []
    late = datetime(2026, 11, 4, 12, tzinfo=timezone.utc)
    assert problems_since(db, 1, late) == ["no successful run for 3.0 days before this one"]


def test_alert_file_appears_and_clears(tmp_path):
    path, shown = tmp_path / "ALERT.txt", []
    alert.notify(["shop: blocked"], path, show=lambda title, body: shown.append(body))
    assert "shop: blocked" in path.read_text() and shown == ["shop: blocked"]
    alert.notify([], path, show=lambda title, body: shown.append(body))
    assert not path.exists() and len(shown) == 1
