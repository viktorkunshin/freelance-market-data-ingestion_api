# Freelance Market Data Ingestion

## Project Overview
This repository is a small, production-minded **data ingestion feasibility study** focused on extracting labor-market signals (skills, rates, demand) from public freelancing marketplaces, using Upwork as the initial target.

The outcome is a practical demonstration of how a Data Engineer approaches:
- validating data sources,
- building a reproducible ingestion + parsing pipeline,
- measuring reliability at scale,
- and making an engineering decision when a source is not feasible.

## Problem Statement
Freelancers and analysts often need evidence-based answers to:
- which skills are in demand,
- how demand shifts over time,
- and what compensation ranges look like.

However, marketplaces frequently employ anti-bot controls that can make HTML-based ingestion unreliable. This project demonstrates a methodical approach to validating feasibility **before** committing to a full pipeline.

## Architecture (ingestion → raw → parse → validation)
The pipeline is intentionally split into clear responsibilities:
- **Ingestion (fetch)**: `upwork_fetcher.py` uses Playwright to fetch **rendered DOM HTML**.
- **RAW layer**: HTML is written to `raw_pages/` (not committed).
- **Parsing**: `upwork_parser.py` extracts structured fields from HTML using a strict source priority.
- **Validation**: `batch_fetch.py` diagnoses source reliability across page types without parallelism.

## Data Source Validation
Upwork visitor **job details ("apply") pages are consistently protected by Cloudflare** in headless browsing.

- Tool: `batch_fetch.py`
- Result (experiment): **0/20 apply pages OK** (20/20 blocked by Cloudflare challenge)
- Implication: HTML ingestion for job details is **not feasible** as a stable production source using headless Playwright, without attempting bypass (explicitly out of scope).

Details: see `docs/data_source_validation.md`.

## Key Engineering Decisions
- **Fail fast on Cloudflare**: `fetch_html()` detects challenge pages and raises `BlockedByCloudflareError` instead of returning “invalid” HTML.
- **Strict source priority in parsing**: `application/ld+json` → `__NUXT_DATA__` (key-based, no hard-coded Vuex paths) → DOM (`data-*` anchors, semantic tags).
- **No bypassing anti-bot**: no CAPTCHA solving, no stealth plugins, no proxy rotation. The goal is feasibility measurement and reproducibility.
- **Decision: stop HTML ingestion for job details**: after measured 0% success rate, the project shifts toward API-first or alternative sources.

## What This Project Demonstrates (DE skills)
- **Source feasibility study**: measuring block rate, page-type segmentation, and anchor availability.
- **Reproducible ingestion**: consistent artifact capture (`raw_pages/`) and deterministic parsing.
- **Robust HTML parsing**: conservative handling of embedded structured data and DOM anchors, explicit `*_missing` flags.
- **Operational thinking**: rate limiting, fail-fast behavior, diagnostic batch tooling.
- **Clean separation of concerns**: fetch vs parse vs validation.

## Repository Structure
Recommended structure:

```
freelance-market-data-ingestion/
├─ README.md
├─ requirements.txt
├─ docs/
│  ├─ architecture.md
│  ├─ data_source_validation.md
│  └─ lessons_learned.md
├─ upwork_fetcher.py
├─ upwork_parser.py
├─ batch_fetch.py
├─ run_one.py
├─ urls.txt
├─ sample_pages/
│  ├─ upwork_job_1.txt
│  ├─ upwork_job_2.txt
│  └─ readme.txt
├─ tests/
│  └─ test_parse_samples.py
└─ raw_pages/  (not committed; local artifacts only)
```

## How to Run

### Setup
Python 3.10+ is required.

Create and activate a virtual environment, then:

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

### Single-page fetch + parse
Fetch one URL, save to `raw_pages/job_page.html`, and parse:

```bash
python run_one.py
```

If Cloudflare blocks the request, the script:
- prints `Blocked by Cloudflare — job page not fetched`
- and writes `raw_pages/blocked_<timestamp>.html`

### Batch validation (diagnostic)
Put URLs in `urls.txt` (one per line), then:

```bash
python batch_fetch.py
```

The script sleeps 30–60 seconds between requests and prints a summary including breakdown by `page_type`.

### Tests
Tests validate parsing on the saved `sample_pages/` HTML snapshots:

```bash
python -m pytest -q
```

## Lessons Learned
- For protected marketplaces, **HTML job-details ingestion can be infeasible** without bypass techniques.
- A short, disciplined feasibility study prevents long-term pipeline fragility.
- Designing parsers with explicit missing flags and conservative structured-data handling pays off even when ingestion constraints change.

More: `docs/lessons_learned.md`.

## Next Steps
- **API-first ingestion**: evaluate official Upwork API coverage and permissions; store raw JSON in `raw_api/` (future).
- **Alternative public sources**: expand to marketplaces with accessible listings.
- **Market intelligence models**: once a stable source is found, build time-based trend tables (skills frequency, emerging skills, bundles).


