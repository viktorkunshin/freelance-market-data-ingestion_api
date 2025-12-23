## Data Source Validation (Upwork public pages)

### Why validate
Before building a full pipeline, we validate:
- whether pages are fetchable at all in a reproducible manner,
- which page types are accessible,
- and which stable anchors exist for extraction.

### Tooling
`batch_fetch.py`:
- reads URLs from `urls.txt`
- fetches sequentially (no parallelism)
- sleeps 30–60 seconds between requests
- records:
  - `page_type`: apply / search / category / other
  - `html_len`
  - `has_ldjson`
  - `has_description_anchor`
  - `blocked` (Cloudflare challenge detected)

### Result (experiment)
Observed outcome for Upwork visitor job details pages:
- **apply pages**: 0/20 OK (20/20 blocked by Cloudflare challenge)

This makes HTML ingestion for job details infeasible as a stable production source in headless mode without bypass (explicitly out of scope).

### What to do with these results
- Treat Upwork job-detail HTML ingestion as **non-viable** for a reliable data pipeline.
- Prefer:
  - API-first ingestion (if officially supported and permitted)
  - other public sources with stable access
  - or higher-level aggregations that do not require blocked pages


