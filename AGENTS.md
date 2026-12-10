# AGENTS.md

Given a watch reference number: show current asking prices and price history from dealer websites. (Forecast: planned, see `docs/ROADMAP.md`.)

## Where to look

| To change | Go to |
| :--- | :--- |
| File paths, dealer list | `config.py`, `dealers.json` |
| Any SQL or table | `database/` |
| Fetching from the internet | `price_sources/` |
| Which watch a title means (brand, reference, dial) | `watch_matching/` |
| Current prices and price history | `price_history/` |
| The collection run, the live lookup of one watch | `collection/` |
| Web endpoints and the search page | `api/` |
| Accuracy measurements | `evaluations/` |

Unused by the product: `legacy_kaggle_model/` (old price model), `one_off_research_scripts/`.

## Rules

- SQL only in `database/`.
- Who may import whom is listed in `tests/test_folder_boundaries.py`. Fix the code, not the list.
- Paths only in `config.py`.
- One real path per thing. No re-export or compatibility files.
- API response fields are used by outside callers. Add fields; do not rename or remove.
- Database table and column names are fixed: real data exists in them.
- Prices are asking prices. Never present them as sale prices.
- Obey robots.txt. A refusal ends the visit.

## Check before finishing

```
python -m pytest tests -q
python -m pyflakes config.py web_links.py api database price_sources price_history watch_matching collection evaluations tests
```
