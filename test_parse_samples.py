from pathlib import Path
from upwork_parser import parse_upwork_job

SAMPLES_DIR = Path("sample_pages")

def main() -> None:
    files = sorted(SAMPLES_DIR.glob("*"))
    if not files:
        raise SystemExit(f"No files found in {SAMPLES_DIR.resolve()}")

    for f in files:
        html = f.read_text(encoding="utf-8", errors="ignore")
        data = parse_upwork_job(html)

        missing = [k for k, v in data.items() if k.endswith("_missing") and v is True]

        print("\n==", f.name)
        print("title:", data.get("job_title"))
        print("payment_type:", data.get("payment_type"))
        print("budget_fixed:", data.get("budget_fixed"),
              "hourly:", data.get("hourly_rate_min"), "-", data.get("hourly_rate_max"))
        print("workload:", data.get("workload"))
        print("experience_level:", data.get("experience_level"))
        print("skills_count:", len(data.get("skills") or []))
        print("client_location:", data.get("client_location"))
        print("client_spent:", data.get("client_spent"))
        print("client_hours:", data.get("client_hours"))
        print("client_member_since:", data.get("client_member_since"))
        print("desc_len:", len(data.get("description_full") or ""))
        print("missing_flags:", missing)

if __name__ == "__main__":
    main()
