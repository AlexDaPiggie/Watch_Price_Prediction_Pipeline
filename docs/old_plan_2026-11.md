> Old plan, kept for reference. Current plan: [ROADMAP.md](ROADMAP.md).

# Watch Map - Implementation Plan

The first local demo is implemented on SQLite. It has reference and dial matching, a search-driven map, recent asking-price comparables, and a historical auction pilot. See [Watch Map guide](WATCH_MAP.md) for current behavior and measurements. The sections below describe the broader product roadmap.

## 1. Product

A user types or pastes a watch (later: a screenshot of a listing). The system:

1. turns it into an editable **watch card**
2. places it on a **map of many watches** and lights up its neighbors
3. gives a **price range**, or says it does not know enough

The map is the core feature. Every backend decision must serve it.

**Decided**
- One input box. Text first, screenshot second, photo later. No shop links.
- Desktop first.
- FastAPI backend first. Simple front-end later.
- Data refreshed daily, as wide as possible.
- Unknown watches get an honest answer, not a confident guess.

**Not in version 1:** photo of a watch as input, phone layout, user accounts, price forecasting (needs months of our own history first).

**Added requirement:** the system keeps running and shows the price **as of the moment of the search**, not the price stored in a prepared dataset.

### Live pricing

| Layer | Does | When |
| :--- | :--- | :--- |
| Scheduled refresh | Re-reads whole store feeds | Every few hours to daily |
| On-demand check | Re-reads the matched products only | While the user searches |
| Freshness rule | Every price shows when it was checked; old or delisted ones are not shown as current | Always |
| Self-maintenance | Source health checks, auto-disable broken sources, retrain on recent prices | Continuous |

Two kinds of price, never mixed:
- **Listed now:** a real price read from a shop, with link and check time.
- **Estimate:** model output when no shop lists it now (discontinued, pre-owned, unknown). Labelled as an estimate.

Limits: coverage is only the sources we read. Years of uptime need an always-on server and occasional human fixes.

### Site test results (2026-11-26)

`scripts/probe_sites.py`, a few requests per site; sites that disallow or block are left alone. Details in `data/probe/sites.json` (local).

| Result | Sites |
| :--- | ---: |
| Shopify product feed | 26 |
| Product tags on pages (2 pages sampled each) | 6 |
| No readable data or no product list found | 13 |
| Blocked or unreachable | 8 |

- Readable includes: Timex, MVMT, Daniel Wellington, Nixon, Shinola, Seiko USA, Movado, Ashford, Long Island Watch, Windup, Topper, Analog:Shift, Hodinkee Shop.
- Not readable with this test: Titan, Casio, Fossil, Skagen, Citizen, Bulova, Jomashop.
- Weak coverage: India and Japan.
- Live single-product lookup tested on 5 US stores: all returned a price in 0.2-0.3 s.
- Not yet checked: site terms, total distinct brands, full catalog sizes, accuracy of the watch/accessory filter.

## 2. Architecture

```
SOURCES                 PIPELINE (batch, daily)                SERVING (FastAPI)

Common Crawl (backfill) ─┐
Approved sites (daily)  ─┼─> raw -> is it a watch? -> extract   text / screenshot
Existing datasets       ─┘      -> normalize -> match entity           │
(seed + training only)          -> quality gate -> database      watch card (user confirms)
                                -> embed -> map position               │
                                          │                     embed -> neighbors
                                          └──── Postgres ───────> match level
                                                + pgvector       price range + map position
```

One shared format (the watch card) for crawled data and user input.

## 3. Stack

| Part | Choice | Why | Status |
| :--- | :--- | :--- | :--- |
| Language | Python 3.12, global environment | Already installed | Installed |
| API | FastAPI, Pydantic, Uvicorn | Your choice | Installed |
| Database | Postgres + pgvector in Docker | Rows and vectors in one place | Docker installed |
| Crawling | httpx, own small crawler | Full control over politeness | Installed |
| Price models | LightGBM, CatBoost | Strong on tables, run on CPU | Installed |
| Text models | PyTorch, Transformers | Extraction and embeddings | Installed |
| Embeddings | Benchmark 2-3 multilingual models (SigLIP 2 is one candidate for text + image) | Japanese and other languages matter | Not tested |
| Map layout | UMAP | 2D positions | To install |
| OCR | Compare RapidOCR, PaddleOCR, Tesseract | Screenshot input | To install |
| Tests | pytest | | Installed |
| Schedule | Windows Task Scheduler first | Simplest with a local database | Open decision |

**Hardware limits:** no NVIDIA GPU found, about 28 GB free disk. So: small models, no stored images or raw pages, filter before saving. Training anything large would need a free cloud GPU.

## 4. Core data model

### Watch card
| Field | Notes |
| :--- | :--- |
| brand, model, reference | Normalized spelling |
| movement | automatic, manual, quartz, solar, smart, unknown |
| case_material, band_material | Controlled lists |
| case_size_mm, year | Nullable |
| condition, box_papers | Nullable |
| title_text | Original text |
| asking_price, currency | Optional for users |
| image_url | Link only |
| field_sources | Per field: `read`, `guessed`, `user`, `missing` |

### Tables
- `sources`: domain, country, language, market type, terms checked on, robots status, enabled
- `listings`: card fields, source, URL, first seen, last seen
- `price_observations`: listing, date, price, currency, price in USD. **Append only.** This becomes our time series.
- `watches`: one row per real product, after matching listings together
- `embeddings`: watch or listing, model version, vector
- `map_positions`: layout version, watch, x, y
- `quality_rejects`: row, rule that failed
- `appraisal_log`: card, match level, no personal data
- `crawl_queue`: includes watches users asked about that we did not know

**Rules**
- Never mix markets silently: `new_retail`, `resale_asking`, `auction_sold`.
- Missing stays missing. Nothing is ever filled in using price.
- Keep original currency; convert with the rate of that day.

## 5. API contract (draft)

| Method and path | Does |
| :--- | :--- |
| `POST /v1/cards/from-text` | Text -> draft card with field sources |
| `POST /v1/cards/from-screenshot` | Image -> draft card (Phase 7) |
| `POST /v1/appraisals` | Confirmed card -> result below |
| `GET /v1/map/points` | Points for a viewport and zoom level |
| `GET /v1/map/layout` | Layout version, bounds, clusters, labels |
| `GET /v1/watches/{id}` | Details and price history |
| `GET /v1/search/suggest` | Autocomplete |
| `POST /v1/feedback` | "Wrong watch" or corrected field |
| `GET /v1/health`, `GET /v1/stats` | Status, data freshness, coverage |

Appraisal result:

```json
{
  "match_level": "similar",
  "confidence": 0.62,
  "map": {"layout_version": 3, "x": 12.4, "y": -3.1},
  "neighbors": [{"watch_id": 81, "similarity": 0.88, "x": 12.1, "y": -3.0}],
  "price": {"low": 180, "high": 310, "currency": "USD", "market": "new_retail", "based_on": 14},
  "verdict": null,
  "queued_for_crawl": true
}
```

### Match levels

| Level | Meaning | Price shown |
| :--- | :--- | :--- |
| `exact` | Same model or reference found | Range |
| `similar` | Close watches only | Wider range, labelled |
| `style_only` | Same brand or style only | None |
| `unknown` | Nothing close, or not a watch | None |

## 6. Phases

Time estimates are guesses assuming 10-15 hours a week.

### Phase 0 - Data test (about 1 week) - GO / NO-GO

**Goal:** prove we can collect enough data before building around it.

1. List 40-60 candidate sites across US, Japan, India, Europe; luxury, mid, fashion.
2. For each: check robots.txt and terms. Record allowed, forbidden, unclear.
3. Check whether product pages carry machine-readable product tags (brand, name, price).
4. Query the Common Crawl index for those domains and sample pages from the newest crawl.
5. Report: sites usable, brands seen, share with price, share with reference, languages, age of data.

**Proposed pass bar (to discuss):** at least 15 sites that allow daily crawling, 200+ brands across both routes, 60%+ of sampled watch pages with brand and price.

**If it fails:** options are fewer sites, monthly refresh from Common Crawl only, affiliate feeds, or asking shops for permission.

### Phase 1 - Foundation (1 week)

1. New folder layout (section 7). Old notebooks and scripts stay until you decide.
2. Postgres + pgvector via Docker Compose, schema migrations.
3. Card schema in Pydantic.
4. Load the existing three datasets as **seed and training data**, tagged by source.
5. Brand normalization table, validation rules, tests.

**Done when:** one command builds the database and loads seed data; rejects are counted with reasons.

### Phase 2 - Thin end-to-end slice (2 weeks)

**Goal:** the whole product working badly but completely, so the map is real early.

1. Baseline extraction: brand dictionary + patterns.
2. Baseline embeddings with a pretrained model.
3. First map layout with UMAP; a rule that places new points from their neighbors.
4. `from-text`, `appraisals`, `map/points` endpoints.
5. A bare test page: input box, card, scatter map that zooms to the result. Not the real front-end.

**Done when:** typing a watch name moves the map to it and lights neighbors.

### Phase 3 - Daily collection (2-3 weeks)

1. Common Crawl backfill for approved domains.
2. Daily crawler: allowlist only, obeys robots.txt, rate limited, generic user agent, no personal details.
3. Rotation: a slice each day; priority for new, stale and user-requested watches.
4. Quality gate: schema, ranges, duplicates, price outliers, per-source volume drop alerts.
5. Daily run report.

**Done when:** it runs 7 days in a row without hand fixes.

### Phase 4 - Core ML on data (3 weeks)

| Task | Baseline | Better | Metric | Your labeling |
| :--- | :--- | :--- | :--- | :--- |
| Is it a watch? | Keywords | Trained text classifier | Precision, recall | ~500 rows |
| Spec extraction | Patterns + dictionary | Token classifier trained from structured listings; an LLM as comparison | F1 per field | ~200 rows (test set) |
| Same-watch matching | Same brand + reference | Blocking + embeddings + pair classifier | Pair precision, recall | ~400 pairs |
| Data quality | Fixed rules | Outlier detection | Error rate in audited sample | ~200 rows |

**Done when:** each has a table "baseline vs better" on a test set you labeled.

### Phase 5 - Map and unknown detection (2-3 weeks)

1. Compare embedding models: are neighbors actually similar? Small hand-judged test set, including Japanese text.
2. Hide whole brands and models, feed them back as unknown.
3. Set match level thresholds from that test.
4. Stable layout: new watches placed by neighbors, full redraw only on purpose, versioned.
5. Cluster labels and level-of-detail for large point counts.

**Done when:** a curve shows answer rate against error rate, and unknown detection is measured.

### Phase 6 - Price ranges (2 weeks)

1. Baselines: median by reference then model then brand; median of neighbors.
2. Models: LightGBM / CatBoost quantile regression, with neighbor features.
3. Conformal calibration so "90% range" is tested to mean about 90%.
4. Splits by watch and by brand, so copies never sit in both train and test.
5. Verdict from asking price: below, within, above range. Wording: compared with **asking prices**, not sales.

**Done when:** it beats both baselines on unseen watches, or we report honestly that it does not.

### Phase 7 - Screenshot input (2 weeks)

1. OCR comparison on 100 screenshots you collect.
2. Find title and price among screen clutter.
3. Reuse the text extraction. Delete uploads after processing.
4. Size and type limits on uploads.

**Done when:** field accuracy is measured per shop layout.

### Phase 8 - Keeping it alive (1-2 weeks)

1. Drift monitoring: new brands, price shifts, source breakage.
2. Retraining: a new model replaces the old only if it scores better on a fixed test set.
3. Model and layout versions recorded; rollback possible.

### Phase 9 - Real front-end (later)

Desktop map experience: universe view, fly-to, lit neighbors, result panel. Designed separately.

## 7. Folder layout

```
app/            FastAPI: routes, schemas, services
pipeline/       collect, filter, extract, match, quality, embed, layout
ml/             training and evaluation per task
db/             migrations
tests/
scripts/        one-off tools
data/           local only, not in git
docs/           this plan, data card, results
legacy/         old pipeline and notebooks (if you agree to move them)
```

## 8. Risks

| Risk | Effect | Response |
| :--- | :--- | :--- |
| Too few sites allow crawling | Narrow, stale data | Phase 0 gate |
| Site terms or copyright | Cannot publish demo or data | Allowlist, links not images, never publish raw data |
| Existing datasets have unclear rights | Public demo exposure | Use for training and tests; decide separately before showing them publicly |
| No GPU | Slow embedding of large sets | Small models, batch only new rows |
| Disk space | Pipeline stops | Store extracted fields only |
| Crawlers break silently | Bad data | Volume and quality alerts |
| PC off | Missed days | Move to a small server later |
| Scope too big | Never finished | Phases 0-2 give a demo; 3-6 give the full ML story |

## 9. Open decisions

1. Phase 0 pass bar: accept the proposed numbers?
2. Where the daily job runs: your PC, or a server (possibly paid)?
3. Time per week, and any deadline?
4. Move old files to `legacy/`?
5. Will the demo be public, or run locally and recorded as video?
