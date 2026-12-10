"""Stream the Amazon Reviews 2023 clothing metadata and keep only watch listings.

The source file is about 18 GB and is never saved to disk. Dropped connections are
resumed from the last complete line.

Usage: python scripts/download_amazon_watches.py
"""

import gzip
import json
import time
import urllib.request
from pathlib import Path

URL = (
    "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/"
    "raw/meta_categories/meta_Clothing_Shoes_and_Jewelry.jsonl"
)
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "amazon"
OUT_PATH = OUT_DIR / "meta_watches.jsonl.gz"
STATS_PATH = OUT_DIR / "download_stats.json"
MAX_RETRIES = 20


def is_watch(record):
    return any("Watches" in category for category in record.get("categories") or [])


def total_size():
    request = urllib.request.Request(URL, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return int(response.headers["Content-Range"].split("/")[-1])


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    size = total_size()
    offset = rows = kept = bad = retries = 0
    next_report = 0

    with gzip.open(OUT_PATH, "wb") as out:
        while offset < size:
            request = urllib.request.Request(URL, headers={"Range": f"bytes={offset}-"})
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    if response.status != 206:
                        raise OSError(f"range request ignored: HTTP {response.status}")
                    for line in response:
                        complete = line.endswith(b"\n") or offset + len(line) >= size
                        if not complete:
                            break  # cut off mid-line, fetch it again
                        offset += len(line)
                        rows += 1
                        retries = 0
                        # cheap byte check before parsing JSON
                        if b"Watches" in line:
                            try:
                                if is_watch(json.loads(line)):
                                    out.write(line)
                                    kept += 1
                            except json.JSONDecodeError:
                                bad += 1
                        if offset >= next_report:
                            print(f"{offset / size:6.1%} rows={rows:,} watches={kept:,}", flush=True)
                            next_report += size // 20
                if offset < size:
                    raise OSError("connection closed early")
            except OSError as error:
                retries += 1
                if retries > MAX_RETRIES:
                    raise
                print(f"retry {retries} at byte {offset:,}: {error}", flush=True)
                time.sleep(min(60, 2 ** retries))

    stats = {"url": URL, "source_bytes": size, "rows_read": rows,
             "watch_rows": kept, "bad_lines": bad}
    STATS_PATH.write_text(json.dumps(stats, indent=2))
    print("DONE", stats)


if __name__ == "__main__":
    main()
