## Lessons Learned

### 1) Feasibility is a first-class deliverable
Measuring access stability (block rate, page-type breakdown) early prevents building pipelines on top of unreliable sources.

### 2) Fail fast beats silent corruption
Returning a Cloudflare challenge HTML as “success” contaminates downstream parsing. Raising a dedicated exception and saving the raw HTML snapshot makes the failure explicit and debuggable.

### 3) Strict separation of responsibilities
Keeping fetch and parse separate:
- enables deterministic unit tests on HTML snapshots,
- avoids hidden network behavior in parsers,
- and makes re-ingestion strategies replaceable.

### 4) Prefer stable anchors and structured data
When HTML is available, prioritize:
- `application/ld+json`
- then embedded state (`__NUXT_DATA__`) with conservative handling
- then DOM `data-*` anchors

### 5) The right decision can be “don’t scrape this”
A data engineering pipeline is only as good as its most fragile dependency. When a source consistently blocks access, the correct engineering decision is to stop and switch to a stable, permitted alternative.


