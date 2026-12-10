# Searching and prices

Turns a watch name into a reference number and dial, and shows the listings behind its asking-price range and history.

## Run locally

```powershell
python -m uvicorn api.server:app --host 127.0.0.1 --port 8000
```

Open the [search page](http://127.0.0.1:8000/) or the [API documentation](http://127.0.0.1:8000/docs). The first request builds the catalog in memory and can take a few seconds. Data file locations are in `config.py`.

Try `Rolex Daytona 126500LN black dial`, then select white. Try `Rolex Oyster Perpetual 124300` and select yellow, blue, or Celebration. Dial choices are shown when a reference has known variants. The photo links to the single-variant dealer listing that supplied it. Dial colors are read from listing titles, not from the photo.

## A watch we have nothing recent on

`POST /v1/appraisals` first asks all dealers through their official product search, saves the listings whose title or `Reference:` line names exactly that brand and reference, then answers. It takes 15-45 seconds, and the response field `live_lookup` says how many dealers answered and what was found. The same watch is not asked for again for six hours. Dealers that have not answered after 35 seconds are left out. Because anyone can trigger it: only brands we already know are looked up, one lookup runs at a time, and at most 60 per hour; otherwise the saved data is returned and `live_lookup` is null. The code is in `collection/live_lookup.py`.

The search gives no listing date, so a watch first seen this way adds to current prices but not to the history by month listed.

## Two kinds of history

- **By month listed** (`GET /v1/listing-history`, and `listing_history` in appraisals): dealer feeds keep old and sold listings with their listing date, so this reaches back to 2015. Leave `dial` out to mix all dials. The price is the last one asked, which may differ from the price on that date.
- **By week observed** (`history` in appraisals): prices seen on our own collection runs, plus imported archive prices.

Reference numbers come from the title, or from a labelled `Reference:` line in the description (agreed with the title in 97% of listings that have both, measured 2026-12-10).

## Rules for what is shown

- A day on which one dealer listed more than 60 products is treated as a website move: those listing dates are false and are left out.
- A month-by-listing trend needs three months with three listings each.
- Prices under $50 are placeholders and are left out of the history.
- Current asking prices: only listings seen in the last 36 hours.
- A price range (middle 50%) needs at least three single-variant listings from two dealers with the same market and condition.
- A trend chart needs at least three weeks with three distinct listings each.
- Auction results and dealer asking prices are never mixed.

## Reproduce the price benchmark

```powershell
python -m evaluations.price_range_benchmark
python -m pytest tests -q
```

Results from the local Kaggle seed on November 27, 2026. Train, calibration, and test used disjoint normalized brand/reference groups. The test split contained 38,338 asking-price rows across 4,837 references. Reference coverage means every listing for a reference fell inside its interval.

| Model | MAE | Median absolute percentage error | Row coverage | Reference coverage | Median interval width |
| --- | ---: | ---: | ---: | ---: | ---: |
| Family median, with brand and global fallbacks | $8,482 | 29.2% | 96.0% | 88.7% | $25,061 |
| Ridge on log price with categorical specs | $8,127 | 27.2% | 96.5% | 88.6% | $22,871 |

Ridge reduced error and interval width on this test. Both approaches fell slightly below the 90% reference coverage target, and their intervals are wide. They remain offline experiments. The app uses observed comparables for its displayed ranges. Report these as held-out Kaggle asking-price results in a portfolio. Validation on later dealer observations and on unseen brands needs separate evaluation.

## Historical pilot

The first local import contains six curated Phillips auction results across two Rolex references and five dial variants. It includes dated public lot links and the original auction currency. Its purpose is to exercise the provenance and display paths while dealer history accumulates. Auction sold results and dealer asking prices remain distinct. The pilot is too sparse for a credible trend.

The optional archive database is populated by a validated, repeatable import. The local pilot CSV is `data/history/pilot.csv`. Use the same columns for future audited observations.

```powershell
python -m price_sources.csv_price_import data/history/pilot.csv
```

```csv
source,url,captured_at,brand,reference,dial,market,condition,price,currency
```

The pilot sources are the [Hong Kong Watch Auction XIV, lots 838-841](https://www.phillips.com/auction/HK080122), [Hong Kong Sessions Fall 2025, lot 8002](https://www.phillips.com/detail/rolex/223305), and [New York Watch Auction XI, lot 106](https://www.phillips.com/detail/rolex/210140).

For archived dealer asking prices, the Common Crawl command queries a small set of selected indexes for one reviewed product URL. It imports only in-stock structured offers with a matching brand, reference, and dial, preserving the crawl timestamp. Check `python -m price_sources.common_crawl_archive --help` for arguments. DNS prevented a live Common Crawl run in the development environment, so archive parsing was verified with a fixture. The six local historical observations came from Phillips directly.
