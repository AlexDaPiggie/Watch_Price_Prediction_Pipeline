"""Every file location and the dealer list. Change them here, nowhere else."""

import json
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"

# every listing seen on dealer websites, with its price and status over time
LISTINGS_DB_PATH = Path(os.environ.get("WATCH_LISTINGS_DB", DATA_DIR / "collector" / "snapshots.db"))
# dated prices from other places: web archives and imported CSV files
PRICE_ARCHIVE_DB_PATH = Path(os.environ.get("WATCH_PRICE_ARCHIVE_DB", DATA_DIR / "history" / "observations.db"))
# list of known watches (brand, model, reference), from Kaggle
REFERENCE_WATCHES_CSV = Path(os.environ.get("WATCH_REFERENCE_CSV", DATA_DIR / "reference_watches" / "Watches.csv"))

# who we say we are when searching a dealer; the file must be reachable on the web
DEALER_SEARCH_PROFILE_URL = os.environ.get(
    "WATCH_SEARCH_PROFILE_URL",
    "https://cdn.jsdelivr.net/gh/AlexDaPiggie/Watch_Price_Prediction_Pipeline"
    "@sell-through-collector/dealer_search_agent_profile.json")

COLLECTION_LOG_PATH = LISTINGS_DB_PATH.with_name("collect.log")
BACKUP_SETTINGS_PATH = LISTINGS_DB_PATH.with_name("settings.json")
DEFAULT_BACKUP_DIR = DATA_DIR / "backups"

_DEALERS = json.loads((PROJECT_DIR / "dealers.json").read_text(encoding="utf-8"))
DEALER_WEBSITES = [dealer["website"] for dealer in _DEALERS]
PREOWNED_ONLY_DEALERS = {dealer["website"] for dealer in _DEALERS if dealer["sells_only_preowned"]}
