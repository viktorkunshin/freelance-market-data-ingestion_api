from __future__ import annotations

import shutil
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from random import randint
from typing import Iterable, Optional
from urllib.parse import urlparse

from upwork_fetcher import BlockedByCloudflareError, fetch_html


RAW_DIR = Path("raw_pages")


@dataclass(frozen=True)
class FetchResult:
    url: str
    page_type: str
    blocked: bool
    html_len: int = 0
    has_ldjson: bool = False
    has_description_anchor: bool = False


def _read_urls(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"urls file not found: {path}")
    urls: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        urls.append(s)
    return urls


def _classify_page_type(url: str) -> str:
    u = url.lower()
    if "/freelance-jobs/apply/" in u or "/apply/" in u:
        return "apply"
    if "/nx/search/jobs" in u or "/search/jobs" in u:
        return "search"
    # category-like: /freelance-jobs/<slug>/ (not apply)
    if "/freelance-jobs/" in u and "/freelance-jobs/apply/" not in u:
        p = urlparse(u).path.rstrip("/")
        parts = [x for x in p.split("/") if x]
        if len(parts) >= 2 and parts[0] == "freelance-jobs":
            return "category"
    return "other"


def _html_flags(html: str) -> tuple[bool, bool]:
    low = (html or "").lower()
    has_ldjson = 'type="application/ld+json"' in low
    has_desc = 'data-test="description"' in low
    return has_ldjson, has_desc


def _iter_blocked_snapshots() -> Iterable[Path]:
    if not RAW_DIR.exists():
        return []
    return RAW_DIR.glob("blocked_*.html")


def _latest_blocked_snapshot(before_ts: float) -> Optional[Path]:
    candidates: list[tuple[float, Path]] = []
    for p in _iter_blocked_snapshots():
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        if m <= before_ts + 2.0:  # small clock drift tolerance
            candidates.append((m, p))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def _save_ok(index: int, html: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = RAW_DIR / f"ok_{index}.html"
    out.write_text(html or "", encoding="utf-8")
    return out


def _save_blocked_index(index: int, before_ts: float) -> Optional[Path]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    src = _latest_blocked_snapshot(before_ts)
    if not src:
        return None
    dst = RAW_DIR / f"blocked_{index}.html"
    try:
        shutil.copyfile(src, dst)
        return dst
    except OSError:
        return None


def main() -> None:
    urls_path = Path("urls.txt")
    urls = _read_urls(urls_path)

    results: list[FetchResult] = []
    type_counts_ok = Counter()
    type_counts_blocked = Counter()

    for i, url in enumerate(urls, start=1):
        page_type = _classify_page_type(url)
        before_ts = time.time()

        try:
            html = fetch_html(url)
            _save_ok(i, html)
            has_ldjson, has_desc = _html_flags(html)
            res = FetchResult(
                url=url,
                page_type=page_type,
                blocked=False,
                html_len=len(html or ""),
                has_ldjson=has_ldjson,
                has_description_anchor=has_desc,
            )
            results.append(res)
            type_counts_ok[page_type] += 1
            print(f"[OK] {page_type} html_len={res.html_len}")
        except BlockedByCloudflareError:
            _save_blocked_index(i, before_ts)
            res = FetchResult(url=url, page_type=page_type, blocked=True)
            results.append(res)
            type_counts_blocked[page_type] += 1
            print(f"[BLOCKED] {page_type} html_len=0")

        if i != len(urls):
            delay = randint(30, 60)
            time.sleep(delay)

    total = len(results)
    ok_count = sum(1 for r in results if not r.blocked)
    blocked_count = sum(1 for r in results if r.blocked)

    print("\n--- summary ---")
    print("timestamp_utc:", datetime.utcnow().isoformat(timespec="seconds") + "Z")
    print("total_urls:", total)
    print("ok_count:", ok_count)
    print("blocked_count:", blocked_count)

    print("\nby_page_type_ok:", dict(type_counts_ok))
    print("by_page_type_blocked:", dict(type_counts_blocked))


if __name__ == "__main__":
    main()


