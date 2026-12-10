# Collecting data

One run visits each dealer in `dealers.json` and keeps what changed. Then, in order: exchange rates, listing labels, backup. It is started by hand; about once a month is the intent. The first run with 12 dealers took 52 minutes.

```powershell
python -m collection.collect_all_dealers
```

The longer the gap between runs, the wider the time window in which a sale is known to have happened.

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

Each run saves a verified, compressed copy to `data/backups/`: the newest 7 plus one per month for 6 months.

```powershell
python -m database.backup --check
```

**The default folder is on the same disk as the database.** To keep copies elsewhere (another drive, or a synced cloud folder that is actually running), create `data/collector/settings.json`:

```json
{"backup_dir": "D:/watch-backups"}
```

To restore: stop any running collection, unpack the chosen `.db.gz` and save it as `data/collector/snapshots.db`.

## Rules

robots.txt is obeyed, requests are 2 seconds apart, no logins, no proxies. Do not publish the collected data.

Shopify dealers also ask automated visitors to sign requests (Web Bot Auth, see each dealer's `/agents.md`). The collector gives its name but does not sign yet. Signing must be added before the site goes public. Live lookups use the dealers' official product search (`search_catalog` at `/api/ucp/mcp`). It requires a public profile saying who is asking: `dealer_search_agent_profile.json`, served from this repository through jsDelivr. The address is in `config.py` and names the branch, so change it there if the branch is renamed or merged.

## Listing labels (watch or not, brand, model)

```powershell
python -m watch_matching.label_collected_listings
```

Rebuilds the `enriched` table. A collection run does this itself; the command is for rebuilding by hand. Needs the reference watches CSV (`config.py`).

```powershell
python -m evaluations.listing_label_accuracy --errors
```

### Test results (2026-11-26)

320 listings, 40 random per dealer, in `evaluations/hand_labeled_titles.csv`. **Labels were written by an AI assistant, not verified by a person.**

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
