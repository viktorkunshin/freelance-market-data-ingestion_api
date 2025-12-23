from __future__ import annotations

from pathlib import Path

from upwork_parser import parse_upwork_job


SAMPLES = [
    ("sample_pages/upwork_job_1.txt", "hourly"),
    ("sample_pages/upwork_job_2.txt", "fixed"),
]


def test_parse_samples_smoke() -> None:
    for path, expected_payment_type in SAMPLES:
        html = Path(path).read_text(encoding="utf-8", errors="ignore")
        data = parse_upwork_job(html)

        assert data["job_title_missing"] is False
        assert isinstance(data["job_title"], str) and data["job_title"].strip()

        assert data["description_full_missing"] is False
        assert isinstance(data["description_full"], str) and len(data["description_full"]) > 20

        assert data["payment_type"] == expected_payment_type
        assert data["payment_type_missing"] is False

        assert isinstance(data["skills"], list)
        assert len(data["skills"]) >= 2
        assert data["skills_missing"] is False

        # client block exists in both samples
        assert data["client_location_missing"] is False
        assert data["client_spent_missing"] is False
        assert data["client_hours_missing"] is False
        assert data["client_member_since_missing"] is False


def test_parse_samples_payment_fields() -> None:
    hourly_html = Path("sample_pages/upwork_job_1.txt").read_text(encoding="utf-8", errors="ignore")
    fixed_html = Path("sample_pages/upwork_job_2.txt").read_text(encoding="utf-8", errors="ignore")

    hourly = parse_upwork_job(hourly_html)
    fixed = parse_upwork_job(fixed_html)

    assert hourly["payment_type"] == "hourly"
    assert hourly["hourly_rate_min_missing"] is False
    assert hourly["hourly_rate_max_missing"] is False
    assert hourly["budget_fixed_missing"] is True

    assert fixed["payment_type"] == "fixed"
    assert fixed["budget_fixed_missing"] is False
    assert fixed["hourly_rate_min_missing"] is True
    assert fixed["hourly_rate_max_missing"] is True


