# Shopify K8s Product Sync

Automatically sync products to your Shopify store using a Kubernetes CronJob. Perfect for dropshippers, inventory managers, and anyone who wants to automate their Shopify catalog.

## What This Does

```
Your product list (JSON file) → Kubernetes CronJob → Shopify Store
                                  (runs every hour)
```

You maintain a simple JSON file with your products. A scheduled job reads it and pushes everything to Shopify — no manual copy-paste, no CSV uploads, no clicking through the admin panel.

## Before You Start

You'll need:

| What | Where to get it |
|------|----------------|
| A **Shopify store** | [sign up here](https://www.shopify.com) |
| A **Shopify API token** | Your Shopify Admin → Settings → Apps → Develop apps |
| A **Kubernetes cluster** | Local (Docker Desktop, minikube) or cloud (AKS, EKS, GKE) |
| **Docker** installed | [Get Docker](https://docs.docker.com/get-docker/) |
| **kubectl** installed | [Install kubectl](https://kubernetes.io/docs/tasks/tools/) |

---

## Step-by-Step Setup

### Step 1: Get Your Shopify Credentials

There are two ways to authenticate. **Use Option A (OAuth) — it's the modern, recommended method.**

---

#### Option A: OAuth Client Credentials (RECOMMENDED ✅)

This is Shopify's newer auth method. You create an app in the Partner Dashboard and get a **Client ID** and **Client Secret**. The worker exchanges these for a short-lived token at startup — more secure, auto-refreshes.

1. Go to **[partners.shopify.com](https://partners.shopify.com)** and log in
2. Click **Apps** (left sidebar) → **Create app**
3. Choose **"Build a custom app for a single store"** (or "Custom app")
4. Give it a name like `k8s-product-sync`
5. Under **Configuration** → **Admin API integration**, click **Configure**
6. Under **Admin API access scopes**, check:
   - ✅ `write_products`
   - ✅ `read_products`
7. Click **Save**
8. You'll see two values. Copy BOTH:
   - **Client ID** (looks like `shp_xxxxx`)
   - **Client Secret** (looks like `shpss_xxxxx`)

> ⚠️ **Save both values somewhere safe.** You'll need them in Step 4. The client secret is shown only once.

---

#### Option B: Legacy Admin API Token (Simple but older method)

Use this if Option A doesn't work for you, or if you already have a token.

1. Log into your **Shopify Admin** panel
2. Go to **Settings** (bottom left) → **Apps and sales channels**
3. Click **Develop apps** (top right)
4. Click **Create an app**, name it `k8s-sync`
5. Under **Configuration** → **Admin API integration**, click **Configure**
6. Under **Admin API access scopes**, check:
   - ✅ `write_products`
   - ✅ `read_products`
7. Click **Save**, then click **Install app**
8. Click **Reveal token once** and **copy it** — you won't see it again

> ⚠️ **Save this token somewhere safe.** You'll need it in Step 4.

### Step 2: Find Your Store Name

Your store name is the subdomain in your Shopify URL:

- If your admin panel is at `https://my-cool-store.myshopify.com/admin`
- Your store name is **`my-cool-store.myshopify.com`**

### Step 3: Clone This Repo

```bash
git clone https://github.com/rajeshradhakrishnanmvk/shopify-k8s-sync.git
cd shopify-k8s-sync
```

### Step 4: Add Your Credentials (SECRET FILE — NEVER COMMIT THIS)

Open `k8s/secret.yaml` in any text editor:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: shopify-creds
type: Opaque
stringData:
  store: "YOUR-STORE-NAME.myshopify.com"    # ← Change this

  # ── Pick ONE auth method below ──

  # Option A: OAuth client credentials (RECOMMENDED)
  client_id: "shp_YOUR_CLIENT_ID"            # ← Paste your Client ID
  client_secret: "shpss_YOUR_SECRET"         # ← Paste your Client Secret

  # Option B: Legacy Admin API token
  # If using this, leave client_id + client_secret empty.
  # token: "shpat_YOUR_TOKEN_HERE"           # ← Uncomment and set this
```

> 💡 **If you used Option A (OAuth):** fill in `client_id` and `client_secret`. Leave `token` commented out.
> 
> 💡 **If you used Option B (legacy token):** uncomment the `token` line and paste your token. Leave `client_id` and `client_secret` empty.
>
> The worker automatically detects which method you configured.

### Step 5: Add Your Products

Open `k8s/configmap.yaml` in a text editor. Replace the sample products with your own. Here's the format:

```json
[
  {
    "title": "My Awesome Product",
    "body_html": "<p>Description in <strong>HTML</strong></p>",
    "vendor": "MyBrand",
    "product_type": "Category",
    "status": "draft",
    "tags": ["tag1", "tag2"],
    "variants": [
      {
        "price": "19.99",
        "sku": "SKU-001",
        "inventory_quantity": 50,
        "option1": "Red"
      }
    ]
  }
]
```

**Important fields explained:**

| Field | What it means | Required? |
|-------|--------------|-----------|
| `title` | Product name shown to customers | ✅ Yes |
| `body_html` | Description (can use HTML tags) | No |
| `vendor` | Brand/manufacturer name | No |
| `product_type` | Category (e.g., "Electronics") | No |
| `status` | `"active"` = visible, `"draft"` = hidden | No (defaults to active) |
| `variants` | Size, color, price options | ✅ At least one required |
| `variants[].price` | Price in your store's currency | ✅ Yes |
| `variants[].sku` | Stock keeping unit (inventory code) | No |
| `variants[].inventory_quantity` | How many in stock | No |
| `variants[].option1` | Variant name (e.g., "Large", "Blue") | No |

> 💡 **Tip:** Set `status` to `"draft"` first to test without customers seeing the products.

### Step 6: Set Up the CronJob Schedule

Open `k8s/cronjob.yaml`. Find this line:

```yaml
schedule: "0 * * * *"
```

This means "every hour at minute 0." You can change it:

| Schedule | Meaning |
|----------|---------|
| `0 * * * *` | Every hour |
| `*/30 * * * *` | Every 30 minutes |
| `0 */6 * * *` | Every 6 hours |
| `0 9 * * *` | Every day at 9:00 AM |

[Cron expression guide](https://crontab.guru) if you want custom timing.

### Step 7: Build the Docker Image

```bash
# Build the image (replace 'your-registry' with your Docker Hub username)
docker build -t your-registry/shopify-sync:latest .

# Push to Docker Hub (so Kubernetes can pull it)
docker push your-registry/shopify-sync:latest
```

Then update `k8s/cronjob.yaml` with your image name:

```yaml
image: your-registry/shopify-sync:latest   # ← Change this
```

### Step 8: Deploy to Kubernetes

```bash
# Deploy all three files
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/cronjob.yaml
```

### Step 9: Test It

Run a one-time test job:

```bash
kubectl create job --from=cronjob/shopify-product-sync shopify-test-run
```

Check if it worked:

```bash
# Watch the job status
kubectl get jobs -w

# See the logs
kubectl logs job/shopify-test-run
```

You should see output like:
```
Loaded 5 product(s) from source
Created: My Awesome Product (id=1234567890)
Sync complete — 5 created, 0 failed
```

### Step 10: Check Your Shopify Store

Go to your Shopify Admin → **Products**. Your products should appear! If you used `"draft"` status, they'll be under "Drafts."

---

## Testing Without Writing to Shopify (Dry Run)

Set the dry run mode to preview what would happen without actually creating products:

```bash
# Create a test job with dry-run enabled
kubectl create job --from=cronjob/shopify-product-sync shopify-dry-run \
  --dry-run=client -o yaml | \
  sed 's/name: shopify-product-sync/name: shopify-dry-run/' | \
  kubectl apply -f - --dry-run=client
```

Or edit the cronjob to add the environment variable:

```yaml
env:
  - name: DRY_RUN
    value: "true"
```

---

## Using an External Product Source

Instead of the ConfigMap, you can pull products from a URL:

Edit `k8s/cronjob.yaml` and change:

```yaml
- name: PRODUCT_SOURCE
  value: "https://your-api.com/products.json"
```

The URL must return a JSON array of products in the same format as `products.json`.

---

## Monitoring & Troubleshooting

### Check if the job is running on schedule

```bash
kubectl get cronjobs
```

Look for `shopify-product-sync` with `LAST SCHEDULE` and `LAST SUCCESSFUL` times.

### See recent job history

```bash
kubectl get jobs --sort-by=.metadata.creationTimestamp
```

### View logs from the most recent run

```bash
# Get the latest job name
LATEST=$(kubectl get jobs --sort-by=.metadata.creationTimestamp -o name | grep shopify | tail -1)
kubectl logs $LATEST
```

### Common Problems

| Problem | Likely Fix |
|---------|-----------|
| `401 Unauthorized` | OAuth: check client_id + client_secret are correct. Legacy: check token is valid and has `write_products` scope. |
| `403 Forbidden` | Token doesn't have `write_products` scope. Check Step 1. |
| `Job not scheduled` | Check `kubectl describe cronjob shopify-product-sync` |
| Products not appearing | Check logs first. If `DRY_RUN=true`, set to `false`. |
| `ImagePullBackOff` | Docker image not pushed or registry is private. Check Step 7. |
| `"Invalid API key"` | You're using a legacy token but the worker expects OAuth. Set `SHOPIFY_CLIENT_ID` + `SHOPIFY_CLIENT_SECRET` **or** `SHOPIFY_TOKEN` — not both. |

---

## Project Structure

```
shopify-k8s-sync/
├── .gitignore              # Files git should ignore
├── Dockerfile              # How to build the Docker image
├── README.md               # This file
├── requirements.txt        # Python dependencies
├── worker.py               # The sync worker script
├── products.json           # Sample products (for reference/testing)
└── k8s/
    ├── configmap.yaml      # Your product list (K8s ConfigMap)
    ├── cronjob.yaml        # The scheduled job definition
    └── secret.yaml         # Shopify credentials (EDIT THIS, DON'T COMMIT)
```

---

## Clean Up

To remove everything from your cluster:

```bash
kubectl delete cronjob shopify-product-sync
kubectl delete configmap shopify-products
kubectl delete secret shopify-creds
```

---

## Need Help?

- [Shopify Admin API docs](https://shopify.dev/docs/api/admin-rest)
- [Kubernetes CronJob docs](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/)
- Open an [issue](https://github.com/rajeshradhakrishnanmvk/shopify-k8s-sync/issues) on this repo
