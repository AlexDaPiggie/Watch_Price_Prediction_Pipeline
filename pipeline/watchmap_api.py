"""Run the local Watch Map with python -m uvicorn pipeline.watchmap_api:app."""

import os
import sqlite3
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from pipeline.backup import DB_PATH
from pipeline.identity import Identity
from pipeline.watch_history import history
from pipeline.watchmap import brand_key, build_catalog


ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="Watch Map", version="0.1.0")


@lru_cache(maxsize=1)
def load_catalog(collector, seed, archive, collector_mtime, seed_mtime, archive_mtime):
    return build_catalog(collector, seed, archive)


def catalog():
    collector = Path(os.environ.get("WATCHMAP_COLLECTOR", DB_PATH))
    seed = Path(os.environ.get("WATCHMAP_SEED", ROOT / "Watches.csv"))
    archive = Path(os.environ.get("WATCHMAP_HISTORY", ROOT / "data" / "history" / "observations.db"))
    try:
        archive_mtime = archive.stat().st_mtime_ns if archive.is_file() else None
        watchmap = load_catalog(collector, seed, archive, collector.stat().st_mtime_ns,
                                seed.stat().st_mtime_ns, archive_mtime)
        return collector, archive, watchmap
    except (FileNotFoundError, sqlite3.Error, ValueError) as error:
        raise HTTPException(503, "Watch Map needs an enriched collector database and Watches.csv.") from error


class Card(BaseModel):
    brand: str = Field(max_length=100)
    reference: str = Field(max_length=60)
    dial: str = Field(default="", max_length=60)


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(ROOT / "watchmap" / "index.html")


@app.get("/v1/map/points")
def points(limit: int = Query(2400, ge=1, le=5000)):
    _, _, watchmap = catalog()
    return {"points": watchmap.points(limit), "catalog_size": len(watchmap.items)}


@app.get("/v1/search")
def search(q: str = Query(min_length=2, max_length=250)):
    _, _, watchmap = catalog()
    return watchmap.search(q)


@app.post("/v1/appraisals")
def appraise(card: Card):
    collector, archive, watchmap = catalog()
    result = watchmap.search(f"{card.brand} {card.reference} {card.dial} dial",
                             selected=Identity(card.brand, card.reference, card.dial))
    point = result["watch"]
    result["history"] = (history(collector, archive, watchmap.watches[
        Identity(brand_key(point["brand"]), point["reference"], point["dial"])
    ]) if point else [])
    return result
