"""Test which watch sites can be collected from, and how good their data is.

Sites that disallow a path in robots.txt, or answer with a block or challenge,
are recorded and left alone. A few requests per site, spaced out.

Usage: python scripts/probe_sites.py
"""

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

USER_AGENT = "watch-map-research/0.1"
DELAY_SECONDS = 2
OUT_PATH = Path(__file__).resolve().parents[1] / "data" / "probe" / "sites.json"

SITES = {
    "japan": ["watchaser.com", "shoppinginjapan.net", "seiyajapan.com", "knot-designs.com",
              "kuoe.jp", "kuronotokyo.com"],
    "india": ["titan.co.in", "hmtwatches.in", "ethoswatches.com", "delhiwatchcompany.com",
              "bangalorewatchcompany.com", "jaipur.watch", "helioswatchstore.com"],
    "brand": ["movado.com", "fossil.com", "timex.com", "mvmt.com", "danielwellington.com",
              "nixon.com", "shinola.com", "bulova.com", "citizenwatch.com", "seikousa.com",
              "casio.com", "skagen.com", "invictawatch.com", "vincerocollective.com",
              "originalgrain.com"],
    "microbrand": ["lorierwatches.com", "baltic-watches.com", "christopherward.com",
                   "halioswatches.com", "noduswatches.com", "zeloswatches.com",
                   "danhenrywatches.com", "brew-watches.com", "unimaticwatches.com"],
    "retailer": ["jomashop.com", "watchmaxx.com", "ashford.com", "certifiedwatchstore.com",
                 "longislandwatch.com", "windupwatchshop.com", "creationwatches.com",
                 "topperjewelers.com", "firstclasswatches.co.uk", "watchshop.com"],
    "preowned": ["bobswatches.com", "watchfinder.com", "analogshift.com",
                 "wannabuyawatch.com", "delraywatch.com", "shop.hodinkee.com"],
}


def fetch(url, limit=8_000_000):
    """Return (status, body text, final url). Status 0 means no connection."""
    time.sleep(DELAY_SECONDS)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(limit)
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            return response.status, body.decode("utf-8", "replace"), response.geturl()
    except urllib.error.HTTPError as error:
        return error.code, "", url
    except Exception:  # DNS, TLS, timeout, truncated gzip
        return 0, "", url


def parse_robots(text):
    """Rules for the '*' agent as (allow, pattern) pairs, plus sitemap urls."""
    rules, sitemaps, agents, in_rules = [], [], [], False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "sitemap":
            sitemaps.append(value)
        elif key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value)
        elif key in ("allow", "disallow"):
            in_rules = True
            if "*" in agents and value:
                rules.append((key == "allow", value))
    return rules, sitemaps


def allowed(rules, url):
    """Longest matching rule wins; Allow wins ties. Supports * and $."""
    path = re.sub(r"^https?://[^/]+", "", url) or "/"
    best = (0, True)
    for is_allow, pattern in rules:
        regex = re.escape(pattern).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        if re.match(regex, path):
            best = max(best, (len(pattern), is_allow))
    return best[1]


def is_watch(title, kind):
    text = f"{title} {kind}".lower()
    accessory = r"strap|band\b|bracelet only|winder|box|tool|gift card|warranty|case\b$"
    return not re.search(accessory, kind.lower() or title.lower())


def summarize_shopify(products):
    watches = [p for p in products if is_watch(p.get("title", ""), p.get("product_type") or "")]
    priced = [p for p in watches
              if any(float(v.get("price") or 0) > 0 for v in p.get("variants", []))]
    vendors = Counter(p.get("vendor") for p in watches)
    return {
        "products": len(products),
        "non_accessory": len(watches),
        "priced": len(priced),
        "with_sku": sum(any(v.get("sku") for v in p.get("variants", [])) for p in watches),
        "brands": len(vendors),
        "top_brands": [name for name, _ in vendors.most_common(8)],
        "product_types": [k for k, _ in Counter(p.get("product_type") for p in products).most_common(6)],
        "latest_update": max((p.get("updated_at", "") for p in products), default=""),
    }


def find_json_ld_product(html):
    blocks = re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I)
    stack = []
    for block in blocks:
        try:
            stack.append(json.loads(block.strip()))
        except json.JSONDecodeError:
            continue
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            if "Product" in str(node.get("@type")):
                brand = node.get("brand")
                return {
                    "name": str(node.get("name"))[:80],
                    "brand": bool(brand),
                    "price": bool(re.search(r'"(price|lowPrice)"', json.dumps(node.get("offers")))),
                    "sku": bool(node.get("sku") or node.get("mpn")),
                }
            stack.extend(node.values())
    return None


def sample_product_urls(sitemaps, rules, host):
    """Walk up to a few sitemap files looking for product pages."""
    queue = [urllib.parse.urljoin(f"https://{host}/", u) for u in sitemaps or ["/sitemap.xml"]]
    queue.sort(key=lambda u: "product" not in u.lower())
    for _ in range(4):
        if not queue:
            break
        url = queue.pop(0)
        if not allowed(rules, url):
            continue
        status, body, _ = fetch(url)
        if status != 200:
            continue
        links = [u.strip() for u in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>", body, re.S)]
        if "<sitemapindex" in body:
            links.sort(key=lambda u: "product" not in u.lower())
            queue = links[:3] + queue
            continue
        pages = [u for u in links if re.search(r"watch|product|/p/|\.html", u, re.I) and allowed(rules, u)]
        if pages:
            return [pages[len(pages) // 3], pages[2 * len(pages) // 3]], len(links)
    return [], 0


def probe(item):
    group, host = item
    result = {"site": host, "group": group}
    status, robots, final = fetch(f"https://{host}/robots.txt")
    if status in (0, 401, 403, 429, 503):
        return {**result, "verdict": "blocked or unreachable", "robots_status": status}
    host = re.sub(r"^https?://([^/]+).*", r"\1", final)
    rules, sitemaps = parse_robots(robots if status == 200 else "")

    url = f"https://{host}/products.json?limit=250"
    if allowed(rules, url):
        status, body, _ = fetch(url)
        result["products_json_status"] = status
        if status == 200 and body.lstrip().startswith("{"):
            try:
                products = json.loads(body).get("products", [])
            except json.JSONDecodeError:
                products = []
            if products:
                return {**result, "verdict": "shopify feed", **summarize_shopify(products)}
        if status in (403, 429):
            return {**result, "verdict": "blocked"}
    else:
        result["products_json_status"] = "disallowed by robots"

    urls, listed = sample_product_urls(sitemaps, rules, host)
    pages = []
    for url in urls:
        status, body, _ = fetch(url)
        if status in (403, 429):
            return {**result, "verdict": "blocked"}
        found = find_json_ld_product(body) if status == 200 else None
        if found:
            pages.append(found)
    verdict = "page tags" if pages else ("no readable data" if urls else "no product list found")
    return {**result, "verdict": verdict, "urls_in_sitemap_file": listed,
            "pages_sampled": len(urls), "pages_with_product_tag": pages}


def safe_probe(item):
    try:
        return probe(item)
    except Exception as error:  # one odd site must not stop the run
        return {"site": item[1], "group": item[0], "verdict": "error", "error": repr(error)}


def main():
    items = [(group, host) for group, hosts in SITES.items() for host in hosts]
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(safe_probe, items))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(results, indent=1), encoding="utf-8")
    for r in results:
        extra = ""
        if r["verdict"] == "shopify feed":
            extra = f"items={r['non_accessory']} priced={r['priced']} sku={r['with_sku']} brands={r['brands']}"
        elif r["verdict"] == "page tags":
            tags = r["pages_with_product_tag"]
            extra = f"tagged={len(tags)}/{r['pages_sampled']} price={sum(t['price'] for t in tags)}"
        print(f"{r['group']:11}{r['site']:28}{r['verdict']:24}{extra}")
    print(Counter(r["verdict"] for r in results))


if __name__ == "__main__":
    main()
