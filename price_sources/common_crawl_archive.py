"""Find old prices of one dealer product page in the Common Crawl web archive.

Usage: python -m price_sources.common_crawl_archive <url> --index CC-MAIN-2025-43 ...
"""

import argparse
import gzip
import io
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import config
from database.price_archive import save_observations
from price_sources.csv_price_import import parse_price_row
from price_sources.polite_http import Blocked, DELAY_SECONDS, FetchError, TLS, USER_AGENT, fetch
from watch_matching.watch_identity import (
    condition_in_title, dial_color_in_title, normalize_brand, normalize_reference, reference_in_title,
)
from web_links import https_url_or_none


MAX_CAPTURE_SIZE = 5_000_000
LD_JSON = re.compile(r'<script\b[^>]*\btype=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)


def index_rows(index, url):
    query = urlencode({"url": url, "output": "json", "filter": "status:200", "matchType": "exact"})
    try:
        body, _ = fetch(f"https://index.commoncrawl.org/{index}-index?{query}")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in body.splitlines() if line.strip()]


def response_html(capture):
    path = capture["filename"]
    if not re.fullmatch(r"crawl-data/[\w./-]+\.warc\.gz", path) or ".." in path.split("/"):
        raise ValueError("unexpected archive path")
    offset, length = int(capture["offset"]), int(capture["length"])
    if offset < 0 or not 0 < length <= MAX_CAPTURE_SIZE:
        raise ValueError("capture byte range outside pilot limit")
    url = f"https://data.commoncrawl.org/{path}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Range": f"bytes={offset}-{offset+length-1}"})
    time.sleep(DELAY_SECONDS)
    with urllib.request.urlopen(request, timeout=30, context=TLS) as response:
        if response.status != 206:
            raise ValueError("archive server did not return a byte range")
        compressed = response.read(length + 1)
    if len(compressed) != length:
        raise ValueError("incomplete archive record")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(MAX_CAPTURE_SIZE + 1)
    if len(raw) > MAX_CAPTURE_SIZE:
        raise ValueError("decompressed record too large")
    warc, _, response = raw.partition(b"\r\n\r\n")
    header, _, payload = response.partition(b"\r\n\r\n")
    if b"WARC-Type: response" not in warc or not re.match(rb"HTTP/\S+ 200\b", header):
        raise ValueError("capture does not contain a successful HTTP response")
    return payload.decode("utf-8", "replace")


def products(html):
    stack = []
    for text in LD_JSON.findall(html):
        try:
            stack.append(json.loads(text))
        except json.JSONDecodeError:
            continue
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            kind = item.get("@type", [])
            if kind == "Product" or isinstance(kind, list) and "Product" in kind:
                yield item
            stack.extend(item.values())


def price_from_capture(capture, html, brand, reference, dial, model, market):
    matched = []
    for item in products(html):
        item_brand = item.get("brand") or ""
        if isinstance(item_brand, dict):
            item_brand = item_brand.get("name") or ""
        name = item.get("name") or ""
        if not isinstance(item_brand, str) or not isinstance(name, str) or normalize_brand(item_brand) != brand:
            continue
        if reference_in_title(name, brand, {reference}) != reference or dial_color_in_title(name, model) != dial:
            continue
        offers = item.get("offers")
        if isinstance(offers, list) and len(offers) == 1:
            offers = offers[0]
        if not isinstance(offers, dict) or offers.get("@type") != "Offer":
            continue
        if str(offers.get("availability", "")).split("/")[-1] != "InStock":
            continue
        if offers.get("price") is not None and offers.get("priceCurrency"):
            matched.append((name, offers))
    if len(matched) != 1:
        return None
    name, offer = matched[0]
    captured = datetime.strptime(capture["timestamp"], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return parse_price_row({"source": "Common Crawl", "url": capture["url"], "captured_at": captured.isoformat(),
                        "brand": brand, "reference": reference, "dial": dial, "market": market,
                        "condition": condition_in_title(name), "price": offer["price"], "currency": offer["priceCurrency"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="One reviewed HTTPS product URL from a dealer")
    parser.add_argument("--index", required=True, action="append", help="e.g. CC-MAIN-2025-43")
    for field in ("brand", "reference", "dial", "model"):
        parser.add_argument(f"--{field}", required=True)
    parser.add_argument("--market", required=True, choices=["Dealer asking", "Retail asking"])
    parser.add_argument("--database", type=Path, default=config.PRICE_ARCHIVE_DB_PATH)
    args = parser.parse_args()
    if not https_url_or_none(args.url) or not urlsplit(args.url).path or len(args.index) > 6:
        parser.error("use one reviewed HTTPS product URL and up to six indexes")
    brand = normalize_brand(args.brand)
    reference = normalize_reference(args.reference, brand)
    if not brand or not reference:
        parser.error("valid brand and reference required")
    for index in args.index:
        if not re.fullmatch(r"CC-MAIN-\d{4}-\d{2}", index):
            parser.error(f"invalid index {index}")
        try:
            captures = index_rows(index, args.url)
            records = []
            for capture in sorted(captures, key=lambda row: row["timestamp"], reverse=True)[:3]:
                if capture.get("url") != args.url:
                    continue
                record = price_from_capture(capture, response_html(capture), brand, reference, args.dial.lower(), args.model, args.market)
                if record:
                    records.append(record)
            print(f"{index}: {len(captures)} captures, {save_observations(args.database, records)} new observations")
        except (OSError, ValueError, KeyError, Blocked, FetchError) as error:
            parser.exit(1, f"{index}: {error}\n")


if __name__ == "__main__":
    main()
