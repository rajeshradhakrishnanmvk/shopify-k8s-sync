#!/usr/bin/env python3
"""
Shopify Product Sync Worker
Reads products from a source (JSON file or external API) and pushes them to Shopify Admin API.
"""

import os
import sys
import json
import time
import logging
from datetime import datetime

import requests

# ── Config from env ──────────────────────────────────────────────
SHOPIFY_STORE = os.environ["SHOPIFY_STORE"]          # yourstore.myshopify.com
SHOPIFY_TOKEN  = os.environ["SHOPIFY_TOKEN"]         # Admin API access token
API_VERSION    = os.getenv("SHOPIFY_API_VERSION", "2024-01")
PRODUCT_SOURCE = os.getenv("PRODUCT_SOURCE", "/data/products.json")  # file path or https:// URL
DRY_RUN        = os.getenv("DRY_RUN", "false").lower() == "true"

BASE_URL = f"https://{SHOPIFY_STORE}/admin/api/{API_VERSION}"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("shopify-sync")


def load_products() -> list[dict]:
    """Load product definitions from the configured source."""
    if PRODUCT_SOURCE.startswith("http://") or PRODUCT_SOURCE.startswith("https://"):
        log.info("Fetching products from %s", PRODUCT_SOURCE)
        resp = requests.get(PRODUCT_SOURCE, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else data.get("products", [])
    else:
        log.info("Loading products from %s", PRODUCT_SOURCE)
        with open(PRODUCT_SOURCE) as f:
            data = json.load(f)
        return data if isinstance(data, list) else data.get("products", [])


def create_product(product: dict) -> dict | None:
    """POST a single product to Shopify. Respects rate limits."""
    url = f"{BASE_URL}/products.json"
    headers = {
        "X-Shopify-Access-Token": SHOPIFY_TOKEN,
        "Content-Type": "application/json",
    }
    if DRY_RUN:
        log.info("DRY RUN — would create: %s", product.get("title", "untitled"))
        return {"id": "dry-run", "title": product.get("title")}

    resp = requests.post(url, headers=headers, json={"product": product}, timeout=30)

    if resp.status_code == 429:
        retry_after = int(resp.headers.get("Retry-After", 2))
        log.warning("Rate limited — sleeping %ds", retry_after)
        time.sleep(retry_after)
        resp = requests.post(url, headers=headers, json={"product": product}, timeout=30)

    if not resp.ok:
        log.error("Shopify error %d: %s", resp.status_code, resp.text[:400])
        return None

    created = resp.json()["product"]
    log.info("Created: %s (id=%s)", created["title"], created["id"])
    return created


def main():
    products = load_products()
    log.info("Loaded %d product(s) from source", len(products))

    if not products:
        log.warning("No products to sync — exiting")
        return

    created = []
    failed = 0
    for i, product in enumerate(products):
        result = create_product(product)
        if result:
            created.append(result)
        else:
            failed += 1
        # Shopify REST rate limit: 2 req/s — be polite
        if not DRY_RUN and i < len(products) - 1:
            time.sleep(0.6)

    log.info("Sync complete — %d created, %d failed", len(created), failed)

    # Write summary for Prometheus / log aggregation
    print(json.dumps({
        "ts": datetime.utcnow().isoformat() + "Z",
        "total": len(products),
        "created": len(created),
        "failed": failed,
    }))

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
