#!/usr/bin/env python3
"""
Shopify Product Sync Worker
Reads products from a source (JSON file or external API) and pushes them to Shopify Admin API.

Supports two auth methods:
  1. Direct token (legacy) — SHOPIFY_TOKEN env var → X-Shopify-Access-Token header
  2. OAuth client credentials (recommended) — SHOPIFY_CLIENT_ID + SHOPIFY_CLIENT_SECRET env vars
     Exchanges them for a short-lived access token at startup, auto-refreshes.
"""

import os
import sys
import json
import time
import logging
from datetime import datetime, timezone

import requests

# ── Config from env ──────────────────────────────────────────────
SHOPIFY_STORE    = os.environ["SHOPIFY_STORE"]              # yourstore.myshopify.com
API_VERSION      = os.getenv("SHOPIFY_API_VERSION", "2024-01")
PRODUCT_SOURCE   = os.getenv("PRODUCT_SOURCE", "/data/products.json")
DRY_RUN          = os.getenv("DRY_RUN", "false").lower() == "true"

# Auth: pick one method — OAuth client credentials (RECOMMENDED) or direct token
SHOPIFY_CLIENT_ID     = os.getenv("SHOPIFY_CLIENT_ID", "")       # from Shopify Partner Dashboard → App → API credentials
SHOPIFY_CLIENT_SECRET = os.getenv("SHOPIFY_CLIENT_SECRET", "")   # from Shopify Partner Dashboard → App → API credentials
SHOPIFY_TOKEN         = os.getenv("SHOPIFY_TOKEN", "")           # legacy: Admin API access token (custom app)

BASE_URL = f"https://{SHOPIFY_STORE}/admin/api/{API_VERSION}"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("shopify-sync")

# ── In-memory token cache (auto-refreshed when expired) ─────────
_cached_token: str | None = None
_cached_token_expires_at: float = 0  # epoch seconds


def _obtain_access_token() -> str:
    """Exchange client_id + client_secret for an access token via OAuth client credentials."""
    global _cached_token, _cached_token_expires_at

    now = time.time()
    if _cached_token and now < _cached_token_expires_at - 60:
        # Token still valid (with 60s safety margin)
        return _cached_token

    log.info("Obtaining OAuth access token via client credentials flow...")
    resp = requests.post(
        f"https://{SHOPIFY_STORE}/admin/oauth/access_token",
        data={
            "grant_type": "client_credentials",
            "client_id": SHOPIFY_CLIENT_ID,
            "client_secret": SHOPIFY_CLIENT_SECRET,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    if not resp.ok:
        log.error("OAuth token request failed (%d): %s", resp.status_code, resp.text[:400])
        raise SystemExit(1)

    data = resp.json()
    _cached_token = data["access_token"]
    _cached_token_expires_at = now + data.get("expires_in", 86400)
    log.info("✓ OAuth token obtained (scope: %s, expires in %ds)", data.get("scope", "?"), data.get("expires_in", 0))
    return _cached_token


def _auth_headers() -> dict[str, str]:
    """Return the Authorization header dict for the chosen auth method."""
    if SHOPIFY_CLIENT_ID and SHOPIFY_CLIENT_SECRET:
        # OAuth client credentials (recommended)
        token = _obtain_access_token()
        return {"X-Shopify-Access-Token": token, "Content-Type": "application/json"}
    elif SHOPIFY_TOKEN:
        # Legacy direct token
        return {"X-Shopify-Access-Token": SHOPIFY_TOKEN, "Content-Type": "application/json"}
    else:
        log.error(
            "No auth method configured. Set either:\n"
            "  SHOPIFY_CLIENT_ID + SHOPIFY_CLIENT_SECRET (recommended OAuth)\n"
            "  SHOPIFY_TOKEN (legacy Admin API token)"
        )
        raise SystemExit(1)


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
    headers = _auth_headers()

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

    print(json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "total": len(products),
        "created": len(created),
        "failed": failed,
    }))

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
