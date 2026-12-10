# Watch Map

Watch Map turns a watch name into a reference and dial, locates it among similar watches, and shows the observations behind its asking-price range and history.

## Run locally

Use Python 3.12, install `requirements.txt`, and put the Kaggle `Watches.csv` in the repository root. The map builds from this seed and the enriched daily SQLite collector. [Collector setup](COLLECTOR.md)

```powershell
python -m uvicorn pipeline.watchmap_api:app --host 127.0.0.1 --port 8000
```

Open [Watch Map](http://127.0.0.1:8000/) or the [API documentation](http://127.0.0.1:8000/docs). The first request builds the catalog in memory and can take a few seconds. Use `WATCHMAP_COLLECTOR`, `WATCHMAP_SEED`, or `WATCHMAP_HISTORY` to point to other local files.

Try `Rolex Daytona 126500LN black dial`, then select white to see the Panda. Try `Rolex Oyster Perpetual 124300` and select yellow, blue, or Celebration. Dial choices are shown when a reference has known variants. The photo links to the single-variant dealer listing that supplied it. The demo uses text from listing titles as its photo evidence.

## Data and model decisions

| Capability | Method | What to show in a portfolio walkthrough |
| --- | --- | --- |
| Data engineering | Daily SQLite state changes, historical observations with provenance, dated FX conversion, and verified backups | Open a comparable and trace its price, currency, timestamp, and source. Explain how a failed feed affects availability observations. |
| Data quality and NLP | Watch filtering, brand and family extraction, exact reference matching, and conservative dial rules | Switch between same-reference dials. Show a listing where the system withholds a photo and explain the evidence required. |
| Unsupervised learning | Character n-gram TF-IDF, cosine similarity, and a two-component truncated SVD projection | Select a watch to zoom to its nearest neighbors. Neighbor ranking uses the full TF-IDF vectors. Map geometry is a two-dimensional approximation. |
| Statistical evaluation | Grouped reference holdout, family-median baseline, Ridge on log price, and split conformal calibration at reference level | Compare error, coverage, and interval width together. Explain what changes when a reference is unseen. |
| Time-series data | Weekly medians by exact variant, source, market, condition label, and currency | Compare historical coverage across dials. A price chart requires at least three weeks with three distinct listings each. |
| Model serving | FastAPI contracts, a local visualization, and explicit insufficient-data responses | Search, edit the watch card, and inspect the comparables and dated source links. |

Kaggle data supplies catalog identities and offline training data. The demo gets its recently checked asking prices from dealer collection, using a 36-hour cutoff. It reports the middle 50% of prices when at least three single-variant listings from two dealers share the same classified market and condition label. Unknown condition is displayed explicitly. Dealer defaults for pre-owned status need wider manual review. A listing with an unknown market can still appear individually. The demo uses the most recent collector snapshot and labels its check time. On-demand dealer checks, an independent human-labeled extraction benchmark, and a hosted release remain future work.

## Reproduce the price benchmark

```powershell
python -m ml.evaluate_watchmap
python -m pytest tests -q
```

Results from the local Kaggle seed on November 27, 2026. Train, calibration, and test used disjoint normalized brand/reference groups. The test split contained 38,338 asking-price rows across 4,837 references. Reference coverage means every listing for a reference fell inside its interval.

| Model | MAE | Median absolute percentage error | Row coverage | Reference coverage | Median interval width |
| --- | ---: | ---: | ---: | ---: | ---: |
| Family median, with brand and global fallbacks | $8,482 | 29.2% | 96.0% | 88.7% | $25,061 |
| Ridge on log price with categorical specs | $8,127 | 27.2% | 96.5% | 88.6% | $22,871 |

Ridge reduced error and interval width on this test. Both approaches fell slightly below the 90% reference coverage target, and their intervals are wide. They remain offline experiments. The Watch Map uses observed comparables for its displayed ranges. Report these as held-out Kaggle asking-price results in a portfolio. Validation on later dealer observations and on unseen brands needs separate evaluation.

## Historical pilot

The first local import contains six curated Phillips auction results across two Rolex references and five dial variants. It includes dated public lot links and the original auction currency. Its purpose is to exercise the provenance and display paths while daily dealer history accumulates. Auction sold results and dealer asking prices remain distinct. The pilot is too sparse for a credible trend.

The optional archive database is populated by a validated, repeatable import. The local pilot CSV is `data/history/pilot.csv`. Use the same columns for future audited observations.

```powershell
python -m pipeline.import_history data/history/pilot.csv
```

```csv
source,url,captured_at,brand,reference,dial,market,condition,price,currency
```

The pilot sources are the [Hong Kong Watch Auction XIV, lots 838–841](https://www.phillips.com/auction/HK080122), [Hong Kong Sessions Fall 2025, lot 8002](https://www.phillips.com/detail/rolex/223305), and [New York Watch Auction XI, lot 106](https://www.phillips.com/detail/rolex/210140).

For archived dealer asking prices, the Common Crawl command queries a small set of selected indexes for one reviewed product URL. It imports only in-stock structured offers with a matching brand, reference, and dial, preserving the crawl timestamp. Check `python -m pipeline.commoncrawl_history --help` for arguments. DNS prevented a live Common Crawl run in the development environment, so archive parsing was verified with a fixture. The six local historical observations came from Phillips directly.
