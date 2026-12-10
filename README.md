# Watch Price Forecasting Pipeline

Type a watch reference number, see what dealers are asking for it and how that price has moved. Forecasting is the next step ([roadmap](docs/ROADMAP.md)).

Pairs with a separate watch detector project that turns a photo into a reference number (connection planned).

## Run

```powershell
pip install -r requirements.txt
python -m collection.collect_all_dealers      # read all dealers (about an hour)
python -m uvicorn api.server:app              # then open http://127.0.0.1:8000
```

Needs the [Kaggle luxury watch listings](https://www.kaggle.com/datasets/philmorekoung11/luxury-watch-listings) file at `data/reference_watches/Watches.csv`.

## How it works

| Step | Folder |
| :--- | :--- |
| Read dealer feeds, web archives, exchange rates | `price_sources/` |
| Store every listing and each price change | `database/` |
| Work out brand, reference number and dial from listing titles | `watch_matching/` |
| Turn listings into current prices and weekly history | `price_history/` |
| Serve it | `api/` |

More: [searching and prices](docs/SEARCH_AND_PRICES.md), [collecting data](docs/COLLECTING_DATA.md).

## Earlier version

The first version, a model that estimates a price from a watch's specifications, is in [`legacy_kaggle_model/`](legacy_kaggle_model/README.md).

## Authors

- **Phong Nguyen (Alex)**
- GitHub: [@AlexDaPiggie](https://github.com/AlexDaPiggie)
- LinkedIn: [Hoai Phong Nguyen](https://www.linkedin.com/in/hoai-phong-nguyen-9367a4384/)
- Portfolio: [Phong Nguyen](https://phongnguyen.vercel.app/)
