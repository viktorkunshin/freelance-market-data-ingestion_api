from __future__ import annotations

from pathlib import Path

from upwork_fetcher import BlockedByCloudflareError, fetch_html
from upwork_parser import parse_upwork_job


def main() -> None:
    url = (
        "https://www.upwork.com/freelance-jobs/apply/Data-Analyst-Contract-Education-Technology-~022003208486234946761/"
    )

    try:
        html = fetch_html(url)
    except BlockedByCloudflareError:
        print("Blocked by Cloudflare — job page not fetched")
        return

    out_dir = Path("raw_pages")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "job_page.html").write_text(html or "", encoding="utf-8")

    data = parse_upwork_job(html or "")

    missing_flags = sorted([k for k, v in data.items() if k.endswith("_missing") and v])

    print("title:", data.get("job_title"))
    print("payment_type:", data.get("payment_type"))

    if data.get("payment_type") == "fixed":
        print("budget_fixed:", data.get("budget_fixed"))
    elif data.get("payment_type") == "hourly":
        print("hourly_rate_min:", data.get("hourly_rate_min"))
        print("hourly_rate_max:", data.get("hourly_rate_max"))
    else:
        print("budget_fixed:", data.get("budget_fixed"))
        print("hourly_rate_min:", data.get("hourly_rate_min"))
        print("hourly_rate_max:", data.get("hourly_rate_max"))

    print("skills:", data.get("skills"))
    print("missing_flags:", missing_flags)


if __name__ == "__main__":
    main()


