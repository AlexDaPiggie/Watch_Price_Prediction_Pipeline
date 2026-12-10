# Daily collector

Takes one snapshot of each dealer in `pipeline/stores.json` and keeps what changed. Then, in order: exchange rates, cleaning, backup.

The first run with 12 dealers took 52 minutes. The scheduled task stops after 2 hours.

## Run

```powershell
python -m pipeline.collect
```

```powershell
python -m pytest tests -q
```

Daily schedule (Windows, once):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/schedule_daily.ps1 -Time 12:00
```

The PC must be on or wake the same day. A missed day widens the time window of any sale that day.

## Output (local, not in git)

- `data/collector/snapshots.db` - SQLite. **This is the only copy of the history. Back it up.**
- `data/collector/collect.log` - one line per store per run

| Table | Holds |
| :--- | :--- |
| `runs` | one row per store per visit, with status |
| `listings` | title, brand field, description, image link, first and last seen |
| `states` | a row only when status or price changes |

| `fx_rates` | European Central Bank rates, units per euro |
| `prices_usd` (view) | each state with `price_usd` at that day's rate |
| `enriched` | watch flag, brand, model per listing |

SQLite for now because it needs no server. The plan's Postgres can replace it later.

## Reading sales correctly

- A sale = a change from `available` to `unavailable`. It happened between `previous_seen_at` and `observed_at`.
- Listings already `unavailable` on first sight have **no known sale date**.
- `unavailable` may also mean reserved or withdrawn. A later return to `available` shows up as a new row.
- `missing` = gone from a completely read feed. Not proof of a sale.
- Prices are asking prices, in the store's currency (`runs.currency`). Use `prices_usd` to compare shops.
- Exquisite Timepieces also sells new stock: only product type `Pre-Owned` is one of a kind.
- Watch Guy NYC shows nearly everything as available. Until sales are observed, do not assume its listings are single watches or that it marks sales.

## Run status

| Status | Meaning |
| :--- | :--- |
| `ok` | whole feed read |
| `partial` | a later page failed; nothing is marked missing |
| `suspicious` | under half the usual count; nothing is marked missing |
| `blocked` | the site refused; it is not worked around |
| `error` | anything else; see `note` |

## Backups

Each run saves a verified, compressed copy to `data/backups/`: the last 7 days plus one per month for 6 months.

```powershell
python -m pipeline.backup --check
```

**The default folder is on the same disk as the database.** To keep copies elsewhere (another drive, or a synced cloud folder that is actually running), create `data/collector/settings.json`:

```json
{"backup_dir": "D:/watch-backups"}
```

To restore: stop any running collection, unpack the chosen `.db.gz` and save it as `data/collector/snapshots.db`.

## Alerts

A Windows notification and `data/collector/ALERT.txt` appear when a store was not read completely, a backup failed, the collector crashed, or more than 36 hours passed since the last good run. The file is removed after a clean run.

Not covered: if the code cannot start at all (for example another git branch without `pipeline/` is checked out), or the PC stays off. Nothing can alert then.

## Rules

robots.txt is obeyed, requests are 2 seconds apart, no logins, no proxies. Do not publish the collected data.

## Cleaning step (watch filter, brand, model)

```powershell
python -m pipeline.enrich
```

Rebuilds the `enriched` table. The daily run does this after collecting; the command is for rebuilding by hand. Needs `Watches.csv`.

```powershell
python -m ml.evaluate --errors
```

### Test results (2026-11-26)

320 listings, 40 random per dealer, in `labels/titles_test.csv`. **Labels were written by an AI assistant, not verified by a person.**

| Watch filter (21 non-watches) | Accuracy | Non-watches removed |
| :--- | ---: | ---: |
| Keep everything | 93.4% | 0 of 21 |
| Shop type rules | 98.4% | 17 of 21 |
| Text classifier | 98.1% | 19 of 21 |
| Rules, then classifier | 99.1% | 20 of 21 |

| Brand and model (299 watches) | Brand correct | Model found | Model right when given |
| :--- | ---: | ---: | ---: |
| Shop brand field only | 60.2% | - | - |
| Dictionary | 96.0% | 68.5% | 98.8% |
| Dictionary + classifier | 96.0% | 69.0% | 98.8% |

- The first run found only 30% of models: the loader dropped every Rolex row. The numbers above are after fixing that bug, so the model figures are not from an untouched test.
- Remaining errors were not tuned against this sample. Improving further needs a new test sample.
- Main gap: model names absent from the older dataset (it covers 28 brands), such as Polerouter or Autavia.
- The brand/model classifier adds almost nothing over the dictionary.

### After adding 4 dealers

Brand-name aliases were added to merge product lines and spellings found in the new data. Two of them (Kurono Tokyo, Marathon) also fix known errors in the test sample, so brand accuracy moved from 96.0% to 97.3% on a sample that is no longer untouched for brands.
