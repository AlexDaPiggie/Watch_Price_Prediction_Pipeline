import io
import json
import zipfile

from collection.collect_all_dealers import run
from database import listings_db as database
from price_sources import ecb_exchange_rates

TABLE = """Date,USD,CHF,CYP,
2026-11-26,1.20,0.90,N/A,
2026-11-25,1.10,0.90,N/A,
"""


def ecb_file(url):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("eurofxref-hist.csv", TABLE)
    return buffer.getvalue()


def visit(db, store, when, currency, price="90"):
    product = {"id": 1, "title": "W", "variants": [{"available": True, "price": price}]}
    database.record(db, store, when, [product], True, currency)


def test_prices_use_the_latest_rate_on_or_before_the_day():
    db = database.connect(":memory:")
    visit(db, "swiss", "2026-11-25T12:00:00+00:00", "CHF")
    visit(db, "euro", "2026-11-29T12:00:00+00:00", "EUR")  # a weekend: no rate that day
    visit(db, "usa", "2026-11-26T12:00:00+00:00", "USD")
    assert ecb_exchange_rates.update(db, fetch=ecb_file) == "2026-11-26"
    rows = dict(db.execute("SELECT store, price_usd FROM prices_usd").fetchall())
    assert rows == {"swiss": 110.0, "euro": 108.0, "usa": 90.0}


def test_missing_currency_falls_back_to_the_stores_known_one():
    db = database.connect(":memory:")
    visit(db, "swiss", "2026-11-25T12:00:00+00:00", "CHF")
    visit(db, "swiss", "2026-11-26T12:00:00+00:00", None, price="180")
    ecb_exchange_rates.update(db, fetch=ecb_file)
    latest = db.execute("SELECT currency, price_usd FROM prices_usd ORDER BY run_id DESC").fetchone()
    assert latest == ("CHF", 240.0)


def test_a_failing_step_is_reported_and_the_rest_still_runs(tmp_path):
    def site(url):
        if url.endswith(("robots.txt", "meta.json")):
            return ("" if url.endswith("robots.txt") else "{}"), url
        product = {"id": 1, "title": "W", "variants": [{"available": True, "price": "1"}]}
        return json.dumps({"products": [product]}), url

    def broken(db_path):
        raise ValueError("no rates")

    done, lines = [], []
    code = run(tmp_path / "a.db", ["shop"], tmp_path / "out", fetch=site, log=lines.append,
               steps=(("exchange rates", broken), ("cleaning", done.append)))
    assert code == 1
    assert [line for line in lines if line.startswith("PROBLEM")] == ["PROBLEM exchange rates failed: no rates"]
    assert done and list((tmp_path / "out").glob("*.gz"))
