"""Check whether pre-owned dealer feeds show which watches sold and when listed.

Reads public product feeds only where robots.txt allows, a few pages per store.

Usage: python scripts/probe_sales_signal.py
"""

import json
from collections import Counter

from probe_sites import allowed, fetch, parse_robots

STORES = ["analogshift.com", "shop.hodinkee.com", "watchaser.com", "www.topperjewelers.com",
          "www.windupwatchshop.com", "seikousa.com"]
MAX_PAGES = 12


def main():
    for store in STORES:
        status, robots, final = fetch(f"https://{store}/robots.txt")
        host = final.split("/")[2]
        rules, _ = parse_robots(robots if status == 200 else "")
        products = []
        for page in range(1, MAX_PAGES + 1):
            url = f"https://{host}/products.json?limit=250&page={page}"
            if not allowed(rules, url):
                break
            status, body, _ = fetch(url)
            if status != 200:
                print(host, "stopped at page", page, "status", status)
                break
            batch = json.loads(body).get("products", [])
            products += batch
            if len(batch) < 250:
                break
        if not products:
            print(host, "no products")
            continue
        sold = [p for p in products if not any(v.get("available") for v in p.get("variants", []))]
        published = sorted(p["published_at"][:10] for p in products if p.get("published_at"))
        recent = Counter(d[:7] for d in published)
        single = sum(len(p.get("variants", [])) == 1 for p in products)
        more = "+" if len(products) == MAX_PAGES * 250 else ""
        print(f"{host:28} products={len(products)}{more} unavailable={len(sold)} "
              f"({len(sold) / len(products):.0%}) one-variant={single / len(products):.0%} "
              f"published {published[0]}..{published[-1]} "
              f"last months={dict(sorted(recent.items())[-4:])}")


if __name__ == "__main__":
    main()
