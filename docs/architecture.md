## Architecture

### Goal
Build a minimal, reproducible ingestion + parsing pipeline and validate whether the Upwork public pages are feasible as a stable data source.

### Components
- **Fetcher (`upwork_fetcher.py`)**
  - Playwright (sync), `headless=True`
  - Waits for either `[data-test="Description"]` or `script[type="application/ld+json"]`
  - Detects Cloudflare challenge pages and fails fast with `BlockedByCloudflareError`
  - Saves blocked HTML snapshots to `raw_pages/blocked_<timestamp>.html`

- **Parser (`upwork_parser.py`)**
  - Pure function: `parse_upwork_job(html: str) -> dict`
  - No network / I/O / browser dependencies
  - Strict source priority:
    1) `application/ld+json`
    2) `__NUXT_DATA__` (key-based search, conservative reference resolution)
    3) DOM anchors (`data-test` / `data-qa` / `data-cy`, semantic tags)
  - Produces explicit `*_missing` flags for each field

- **Validation (`batch_fetch.py`)**
  - Sequential requests (no parallelism)
  - Sleeps 30–60s between fetches
  - Records simple diagnostics:
    - page type (apply/search/category/other)
    - html length
    - availability of anchors (`ld+json`, `[data-test="Description"]`)

### Data Layers
- **RAW HTML**: written to `raw_pages/` (never committed)
- **Parsed records**: printed to console for demonstration; intended next step is writing to normalized storage (DB/Parquet)


