from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Iterable, Optional

from bs4 import BeautifulSoup


def parse_upwork_job(html: str) -> dict:
    """
    Parse a rendered Upwork job details HTML into a normalized dict.

    CRITICAL properties:
    - Pure function: no network, no file I/O.
    - Source priority (strict):
        1) application/ld+json
        2) __NUXT_DATA__ (key-based search; no hard-coded state.vuex paths)
        3) DOM (data-test / data-qa / data-cy / semantics)
    - No usage of brittle CSS classes (air3-*, data-v-*).
    """

    soup = BeautifulSoup(html or "", "html.parser")

    # ----------------------------
    # Helpers: basic normalization
    # ----------------------------

    def _set(out: dict, key: str, value: Any) -> None:
        out[key] = value
        out[f"{key}_missing"] = value is None or value == []  # list field uses [] when missing

    def _clean_ws(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip()

    def _html_to_text(fragment: str) -> str:
        # ld+json.description is HTML; convert to readable text.
        # Keep newlines between blocks for NLP (then normalize excessive whitespace).
        s = BeautifulSoup(fragment or "", "html.parser").get_text("\n")
        # Collapse multiple blank lines, keep single newlines.
        s = re.sub(r"\n[ \t]*\n+", "\n\n", s)
        return s.strip()

    def _parse_money_to_float(s: str) -> Optional[float]:
        # Handles: "$300.00", "$6.7K", "$22K", "$2.3B" (best-effort)
        if not s:
            return None
        t = s.strip()
        t = t.replace(",", "")
        m = re.search(r"(-?\$?\s*)(\d+(?:\.\d+)?)([KMB])?", t, re.IGNORECASE)
        if not m:
            return None
        num = float(m.group(2))
        suffix = (m.group(3) or "").upper()
        mult = {"": 1.0, "K": 1_000.0, "M": 1_000_000.0, "B": 1_000_000_000.0}.get(suffix)
        if mult is None:
            return None
        return num * mult

    def _parse_hours_to_float(s: str) -> Optional[float]:
        # Handles "487 hours" / "685.17 hours"
        if not s:
            return None
        t = s.replace(",", "").strip()
        m = re.search(r"(\d+(?:\.\d+)?)\s*hours?\b", t, re.IGNORECASE)
        if not m:
            return None
        return float(m.group(1))

    def _parse_member_since_date(s: str) -> Optional[str]:
        # Input examples: "Member since Jan 19, 2023", "Member since Sep 7, 2021"
        if not s:
            return None
        m = re.search(r"Member since\s+(.+)$", s.strip(), re.IGNORECASE)
        if not m:
            return None
        raw = m.group(1).strip()
        # Upwork visitor pages in sample are English month names.
        for fmt in ("%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(raw, fmt).date().isoformat()
            except ValueError:
                pass
        return None

    def _normalize_payment_type(s: str) -> Optional[str]:
        if not s:
            return None
        t = s.strip().lower()
        if "hour" in t:
            return "hourly"
        if "fixed" in t:
            return "fixed"
        return None

    def _normalize_project_type(s: str) -> Optional[str]:
        if not s:
            return None
        t = s.strip().lower()
        if "one-time" in t:
            return "one-time"
        if "ongoing" in t:
            return "ongoing"
        return None

    # ---------------------------------------
    # 1) application/ld+json (JobPosting)
    # ---------------------------------------

    def _iter_ld_json_objects() -> Iterable[dict]:
        for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
            if not tag.string:
                continue
            text = tag.string.strip()
            if not text:
                continue
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                yield data
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        yield item

    def _pick_jobposting_ld_json() -> Optional[dict]:
        # Prefer exact JobPosting object.
        for obj in _iter_ld_json_objects():
            t = obj.get("@type")
            if t == "JobPosting":
                return obj
            # Sometimes @type could be a list.
            if isinstance(t, list) and "JobPosting" in t:
                return obj
        return None

    ld_job = _pick_jobposting_ld_json() or {}

    # ---------------------------------------
    # 2) __NUXT_DATA__ (key-based search)
    # ---------------------------------------

    def _load_nuxt_payload() -> Optional[Any]:
        tag = soup.find("script", attrs={"id": "__NUXT_DATA__", "type": "application/json"})
        if not tag or not tag.string:
            return None
        try:
            return json.loads(tag.string)
        except json.JSONDecodeError:
            return None

    nuxt = _load_nuxt_payload()

    def _walk(obj: Any) -> Iterable[Any]:
        """Yield all nodes (dict/list/scalars) in a JSON-like structure."""
        stack = [obj]
        while stack:
            cur = stack.pop()
            yield cur
            if isinstance(cur, dict):
                for v in cur.values():
                    stack.append(v)
            elif isinstance(cur, list):
                for v in cur:
                    stack.append(v)

    def _nuxt_resolve_ref(payload: Any, v: Any, expected_type: Optional[type] = None) -> Any:
        """
        Nuxt payload sometimes stores shared values by index. We avoid assumptions:
        - Resolve only when value is an int and payload[int] matches expected_type.
        - For numeric expected types, *do not* resolve unless payload[int] is numeric too.
        """
        if payload is None:
            return v
        if isinstance(v, bool):
            return v
        if not isinstance(v, int):
            return v
        if not isinstance(payload, list):
            return v
        if v < 0 or v >= len(payload):
            return v
        candidate = payload[v]
        if expected_type is None:
            # Conservative: only resolve to string/dict/list, never to numbers,
            # to avoid confusing real amounts (e.g. 300) with indexes.
            if isinstance(candidate, (str, dict, list, bool)) or candidate is None:
                return candidate
            return v
        if expected_type in (int, float):
            return candidate if isinstance(candidate, (int, float)) else v
        return candidate if isinstance(candidate, expected_type) else v

    def _nuxt_resolve_deep(payload: Any, obj: Any, depth: int = 0, max_depth: int = 4) -> Any:
        """Resolve index references for dict/list/string/booleans conservatively."""
        if depth >= max_depth:
            return obj
        obj = _nuxt_resolve_ref(payload, obj, None)
        if isinstance(obj, dict):
            return {k: _nuxt_resolve_deep(payload, v, depth + 1, max_depth) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_nuxt_resolve_deep(payload, v, depth + 1, max_depth) for v in obj]
        return obj

    def _pick_best_nuxt_job(payload: Any) -> Optional[dict]:
        if payload is None:
            return None
        best_score: Optional[int] = None
        best_node: Optional[dict] = None
        for node in _walk(payload):
            if not isinstance(node, dict):
                continue
            # Job dict in samples has both title & description and budget-like fields.
            score = 0
            if "title" in node:
                score += 2
            if "description" in node:
                score += 3
            if "budget" in node:
                score += 2
            if "postedOn" in node or "publishTime" in node:
                score += 1
            if "contractorTier" in node:
                score += 1
            if "clientActivity" in node:
                score += 1
            # Anti-false-positive:
            # require both title+description and at least one job-unique marker
            # (present in our samples) to avoid accidentally selecting similarJobs, etc.
            has_title = "title" in node
            has_desc = "description" in node
            has_unique = ("ciphertext" in node) or ("uid" in node)
            if score >= 6 and has_title and has_desc and has_unique:
                if best_score is None or score > best_score:
                    best_score = score
                    best_node = node
        return best_node

    def _pick_best_nuxt_buyer(payload: Any) -> Optional[dict]:
        if payload is None:
            return None
        best_score: Optional[int] = None
        best_node: Optional[dict] = None
        for node in _walk(payload):
            if not isinstance(node, dict):
                continue
            score = 0
            if "isPaymentMethodVerified" in node:
                score += 3
            if "stats" in node:
                score += 2
            if "location" in node:
                score += 2
            if "company" in node:
                score += 1
            if "contractDate" in node:
                score += 2
            # Anti-false-positive:
            # require verified+stats and (contractDate OR location) to avoid picking other entities.
            has_verified = "isPaymentMethodVerified" in node
            has_stats = "stats" in node
            has_identity = ("contractDate" in node) or ("location" in node)
            if score >= 7 and has_verified and has_stats and has_identity:
                if best_score is None or score > best_score:
                    best_score = score
                    best_node = node
        return best_node

    nuxt_job_raw = _pick_best_nuxt_job(nuxt)
    nuxt_job = _nuxt_resolve_deep(nuxt, nuxt_job_raw) if nuxt_job_raw else None

    nuxt_buyer_raw = _pick_best_nuxt_buyer(nuxt)
    nuxt_buyer = _nuxt_resolve_deep(nuxt, nuxt_buyer_raw) if nuxt_buyer_raw else None

    # -------------------------
    # 3) DOM extraction helpers
    # -------------------------

    def _dom_job_title() -> Optional[str]:
        h1 = soup.find("main", attrs={"id": "main"})
        if h1:
            h1 = h1.find("h1")
        else:
            h1 = soup.find("h1")
        return _clean_ws(h1.get_text(" ", strip=True)) if h1 else None

    def _dom_description_summary() -> Optional[str]:
        # Upwork uses data-test="Description" in both samples.
        root = soup.find(attrs={"data-test": "Description"})
        if not root:
            return None
        # Prefer <p> text inside (summary paragraph).
        p = root.find("p")
        if p and p.get_text(strip=True):
            return p.get_text(" ", strip=True)
        # Fallback to all text under the node.
        t = root.get_text(" ", strip=True)
        return t or None

    def _dom_description_full() -> Optional[str]:
        """
        DOM-only fallback for full description:
        - collect all <p> inside [data-test="Description"]
        - plus any <li> within the same block
        This yields the richest text for NLP when ld+json / Nuxt are missing.
        """
        root = soup.find(attrs={"data-test": "Description"})
        if not root:
            return None

        parts: list[str] = []

        for p in root.find_all("p"):
            txt = _clean_ws(p.get_text(" ", strip=True))
            if txt:
                parts.append(txt)

        for li in root.find_all("li"):
            txt = _clean_ws(li.get_text(" ", strip=True))
            if txt:
                parts.append(f"- {txt}")

        if not parts:
            txt = _clean_ws(root.get_text(" ", strip=True))
            return txt or None

        text = "\n".join(parts).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text or None

    def _dom_features_li_by_data_cy(data_cy: str):
        return soup.find(attrs={"data-cy": data_cy})

    def _dom_project_type() -> Optional[str]:
        node = _dom_features_li_by_data_cy("briefcase-outlined")
        if not node:
            return None
        # Take nearest <li> and its strong text.
        li = node.find_parent("li") or node
        strong = li.find("strong")
        return _clean_ws(strong.get_text(" ", strip=True)) if strong else None

    def _dom_experience_level() -> Optional[str]:
        node = _dom_features_li_by_data_cy("expertise")
        if not node:
            return None
        li = node.find_parent("li") or node
        strong = li.find("strong")
        return _clean_ws(strong.get_text(" ", strip=True)) if strong else None

    def _dom_workload() -> Optional[str]:
        node = _dom_features_li_by_data_cy("clock-hourly")
        if not node:
            return None
        li = node.find_parent("li") or node
        strong = li.find("strong")
        return _clean_ws(strong.get_text(" ", strip=True)) if strong else None

    def _dom_duration() -> Optional[str]:
        node = _dom_features_li_by_data_cy("duration2")
        if not node:
            return None
        li = node.find_parent("li") or node
        strong = li.find("strong")
        return _clean_ws(strong.get_text(" ", strip=True)) if strong else None

    def _dom_budget_fixed() -> Optional[float]:
        node = _dom_features_li_by_data_cy("fixed-price")
        if not node:
            return None
        li = node.find_parent("li") or node
        # Find first <strong> within that li.
        strong = li.find("strong")
        return _parse_money_to_float(strong.get_text(" ", strip=True) if strong else "")

    def _dom_hourly_rates() -> tuple[Optional[float], Optional[float]]:
        node = _dom_features_li_by_data_cy("clock-timelog")
        if not node:
            return (None, None)
        li = node.find_parent("li") or node
        # In samples: two <strong> values inside the li when range exists.
        values = []
        for st in li.find_all("strong"):
            v = _parse_money_to_float(st.get_text(" ", strip=True))
            if v is not None:
                values.append(v)
        if not values:
            return (None, None)
        if len(values) == 1:
            return (values[0], None)
        return (min(values), max(values))

    def _dom_payment_type() -> Optional[str]:
        # Based on which price widget exists in features.
        # IMPORTANT:
        # - "clock-hourly" is workload (hrs/week) and must NOT imply hourly payment.
        # - Hourly payment is reliably indicated by "clock-timelog" (hourly rate widget).
        if soup.find(attrs={"data-cy": "clock-timelog"}):
            return "hourly"
        if soup.find(attrs={"data-cy": "fixed-price"}):
            return "fixed"
        return None

    def _dom_skills() -> list[str]:
        # We avoid brittle CSS classes. Use heading text + presence of data-test popper.
        skills: list[str] = []
        section = None
        for h5 in soup.find_all("h5"):
            if _clean_ws(h5.get_text(" ", strip=True)).lower() == "skills and expertise":
                section = h5.find_parent("section")
                break
        if not section:
            return []

        # Skills in samples are in "line clamp" divs with tabindex=-1 (visible and popover).
        # We extract all such leaf texts within the section, then filter obvious non-skills.
        raw_texts: list[str] = []
        for div in section.find_all("div", attrs={"tabindex": True}):
            txt = div.get_text(" ", strip=True)
            if txt:
                raw_texts.append(_clean_ws(txt))

        # If tabindex heuristic fails, fallback to collecting short badge-like texts:
        # all text nodes near "+ N more" popper content are still within section.
        if not raw_texts:
            raw_texts = [_clean_ws(t) for t in section.stripped_strings if t]

        # Filter out headings / UI labels.
        blacklist = {
            "skills and expertise",
            "mandatory skills",
            "skills",
            "expertise",
            "more",
        }
        for t in raw_texts:
            tl = t.lower()
            if tl in blacklist:
                continue
            if re.fullmatch(r"\+\s*\d+\s*more", t, flags=re.IGNORECASE):
                continue
            # Extra filters to reduce noise on redesigns:
            # - labels often contain ":" (e.g. "Proposals:")
            # - too many words usually means it's not a skill chip
            if ":" in t:
                continue
            if len(t.split()) > 4:
                continue
            # Avoid adding very long texts (not skill chips).
            if len(t) > 60:
                continue
            skills.append(t)

        # De-duplicate while preserving order.
        seen = set()
        out = []
        for s_ in skills:
            key = s_.strip()
            if not key:
                continue
            if key.lower() in seen:
                continue
            seen.add(key.lower())
            out.append(key)
        return out

    def _dom_client_location() -> Optional[str]:
        li = soup.find("li", attrs={"data-qa": "client-location"})
        if not li:
            return None
        country = li.find("strong")
        country_txt = _clean_ws(country.get_text(" ", strip=True)) if country else ""
        # City is often the first "nowrap" span.
        spans = li.find_all("span")
        city_txt = ""
        if spans:
            city_txt = _clean_ws(spans[0].get_text(" ", strip=True))
        if country_txt and city_txt:
            return f"{country_txt}, {city_txt}"
        return country_txt or None

    def _dom_client_spent() -> Optional[float]:
        node = soup.find(attrs={"data-qa": "client-spend"})
        if not node:
            return None
        return _parse_money_to_float(node.get_text(" ", strip=True))

    def _dom_client_hours() -> Optional[float]:
        node = soup.find(attrs={"data-qa": "client-hours"})
        if not node:
            return None
        return _parse_hours_to_float(node.get_text(" ", strip=True))

    def _dom_client_member_since() -> Optional[str]:
        node = soup.find(attrs={"data-qa": "client-contract-date"})
        if not node:
            return None
        return _parse_member_since_date(node.get_text(" ", strip=True))

    def _dom_payment_verified() -> Optional[bool]:
        # Visitor pages may contain this as text; best-effort.
        text = soup.get_text(" ", strip=True)
        if re.search(r"\bPayment verified\b", text, re.IGNORECASE):
            return True
        return None

    # -----------------------------
    # Extraction: apply priorities
    # -----------------------------

    out: dict[str, Any] = {}

    # job_title
    job_title = None
    if isinstance(ld_job, dict):
        jt = ld_job.get("title")
        if isinstance(jt, str) and jt.strip():
            job_title = _clean_ws(jt)
    if job_title is None and isinstance(nuxt_job, dict):
        jt = nuxt_job.get("title")
        jt = _nuxt_resolve_ref(nuxt, jt, str)
        if isinstance(jt, str) and jt.strip():
            job_title = _clean_ws(jt)
    if job_title is None:
        job_title = _dom_job_title()
    _set(out, "job_title", job_title)

    # description_full (NLP-friendly)
    description_full = None
    if isinstance(ld_job, dict):
        desc = ld_job.get("description")
        if isinstance(desc, str) and desc.strip():
            description_full = _html_to_text(desc)
    if description_full is None and isinstance(nuxt_job, dict):
        desc = nuxt_job.get("description")
        desc = _nuxt_resolve_ref(nuxt, desc, str)
        if isinstance(desc, str) and desc.strip():
            description_full = desc.strip()
    if description_full is None:
        # DOM fallback: collect all <p> + <li> inside [data-test="Description"].
        description_full = _dom_description_full()
    _set(out, "description_full", description_full)

    # payment_type
    payment_type = None
    # ld+json: no reliable field confirmed for this purpose.
    if payment_type is None and isinstance(nuxt_job, dict):
        ext = nuxt_job.get("extendedBudgetInfo")
        ext = _nuxt_resolve_ref(nuxt, ext, dict)
        ext = _nuxt_resolve_deep(nuxt, ext) if isinstance(ext, dict) else None
        hb_min = hb_max = None
        if isinstance(ext, dict):
            hb_min = _nuxt_resolve_ref(nuxt, ext.get("hourlyBudgetMin"), (int))  # may be ref
            hb_max = _nuxt_resolve_ref(nuxt, ext.get("hourlyBudgetMax"), (int))
            # If refs, try numeric resolution.
            hb_min = _nuxt_resolve_ref(nuxt, hb_min, (int))
            hb_max = _nuxt_resolve_ref(nuxt, hb_max, (int))
        if isinstance(hb_min, (int, float)) or isinstance(hb_max, (int, float)):
            payment_type = "hourly"
        else:
            budget = nuxt_job.get("budget")
            budget = _nuxt_resolve_ref(nuxt, budget, dict)
            budget = _nuxt_resolve_deep(nuxt, budget) if isinstance(budget, dict) else None
            amt = None
            if isinstance(budget, dict):
                amt = budget.get("amount")
                # amount can be ref or literal; accept literal if numeric.
                if isinstance(amt, int):
                    amt = _nuxt_resolve_ref(nuxt, amt, (int))
                if isinstance(amt, (int, float)) and amt > 0:
                    payment_type = "fixed"
    if payment_type is None:
        payment_type = _dom_payment_type()
    _set(out, "payment_type", payment_type)

    # budget_fixed / hourly_rate_min / hourly_rate_max
    budget_fixed = None
    hourly_rate_min = None
    hourly_rate_max = None

    if payment_type == "fixed":
        # ld+json baseSalary (not confirmed universally; best-effort only)
        if isinstance(ld_job, dict):
            base = ld_job.get("baseSalary")
            if isinstance(base, dict):
                # Schema.org MonetaryAmount can be nested; try value first.
                val = base.get("value")
                if isinstance(val, dict):
                    amt = val.get("value")
                    if isinstance(amt, (int, float)):
                        budget_fixed = float(amt)
                elif isinstance(val, (int, float)):
                    budget_fixed = float(val)
        if budget_fixed is None and isinstance(nuxt_job, dict):
            budget = nuxt_job.get("budget")
            budget = _nuxt_resolve_ref(nuxt, budget, dict)
            budget = _nuxt_resolve_deep(nuxt, budget) if isinstance(budget, dict) else None
            if isinstance(budget, dict):
                amt = budget.get("amount")
                if isinstance(amt, int):
                    # Resolve only if it actually points to numeric; otherwise treat literal.
                    resolved = _nuxt_resolve_ref(nuxt, amt, (int))
                    amt = resolved if isinstance(resolved, (int, float)) else amt
                if isinstance(amt, (int, float)) and amt > 0:
                    budget_fixed = float(amt)
        if budget_fixed is None:
            budget_fixed = _dom_budget_fixed()
    elif payment_type == "hourly":
        if isinstance(nuxt_job, dict):
            ext = nuxt_job.get("extendedBudgetInfo")
            ext = _nuxt_resolve_ref(nuxt, ext, dict)
            ext = _nuxt_resolve_deep(nuxt, ext) if isinstance(ext, dict) else None
            if isinstance(ext, dict):
                hb_min = ext.get("hourlyBudgetMin")
                hb_max = ext.get("hourlyBudgetMax")
                if isinstance(hb_min, int):
                    resolved = _nuxt_resolve_ref(nuxt, hb_min, (int))
                    hb_min = resolved if isinstance(resolved, (int, float)) else hb_min
                if isinstance(hb_max, int):
                    resolved = _nuxt_resolve_ref(nuxt, hb_max, (int))
                    hb_max = resolved if isinstance(resolved, (int, float)) else hb_max
                if isinstance(hb_min, (int, float)):
                    hourly_rate_min = float(hb_min)
                if isinstance(hb_max, (int, float)):
                    hourly_rate_max = float(hb_max)
        if hourly_rate_min is None and hourly_rate_max is None:
            hourly_rate_min, hourly_rate_max = _dom_hourly_rates()

    _set(out, "budget_fixed", budget_fixed)
    _set(out, "hourly_rate_min", hourly_rate_min)
    _set(out, "hourly_rate_max", hourly_rate_max)

    # workload
    workload = None
    # ld+json: no confirmed field.
    if isinstance(nuxt_job, dict):
        wl = nuxt_job.get("workload")
        wl = _nuxt_resolve_ref(nuxt, wl, str)
        if isinstance(wl, str) and wl.strip():
            workload = _clean_ws(wl)
    if workload is None:
        workload = _dom_workload()
    _set(out, "workload", workload)

    # project_duration
    project_duration = None
    if isinstance(nuxt_job, dict):
        # In samples, duration label exists as "durationLabel" or inside engagementDuration.label.
        dur = nuxt_job.get("durationLabel")
        dur = _nuxt_resolve_ref(nuxt, dur, str)
        if isinstance(dur, str) and dur.strip() and dur.strip().lower() != "not sure":
            project_duration = _clean_ws(dur)
        if project_duration is None:
            eng = nuxt_job.get("engagementDuration")
            eng = _nuxt_resolve_ref(nuxt, eng, dict)
            eng = _nuxt_resolve_deep(nuxt, eng) if isinstance(eng, dict) else None
            if isinstance(eng, dict):
                lbl = eng.get("label")
                lbl = _nuxt_resolve_ref(nuxt, lbl, str)
                if isinstance(lbl, str) and lbl.strip() and lbl.strip().lower() != "not sure":
                    project_duration = _clean_ws(lbl)
    if project_duration is None:
        project_duration = _dom_duration()
    _set(out, "project_duration", project_duration)

    # project_type
    project_type = None
    if isinstance(nuxt_job, dict):
        # Avoid assuming structure; search for known strings inside the job dict.
        for node in _walk(nuxt_job):
            if isinstance(node, str):
                norm = _normalize_project_type(node)
                if norm:
                    project_type = norm
                    break
    if project_type is None:
        project_type = _normalize_project_type(_dom_project_type() or "")
    _set(out, "project_type", project_type)

    # experience_level
    experience_level = None
    # ld+json: no confirmed field.
    # nuxt: contractorTier present but mapping is not confirmed; do not guess.
    if experience_level is None:
        experience_level = _dom_experience_level()
    _set(out, "experience_level", experience_level)

    # skills (full list)
    skills: list[str] = []
    # ld+json: only use if it is an explicit list; do not guess from strings.
    if isinstance(ld_job, dict):
        ld_sk = ld_job.get("skills")
        if isinstance(ld_sk, list):
            skills = [_clean_ws(str(x)) for x in ld_sk if isinstance(x, str) and x.strip()]
    # nuxt: use only from job-like dict, without scanning whole page (avoid mixing similarJobs).
    if not skills and isinstance(nuxt_job, dict):
        quals = nuxt_job.get("qualifications")
        quals = _nuxt_resolve_ref(nuxt, quals, dict)
        quals = _nuxt_resolve_deep(nuxt, quals) if isinstance(quals, (dict, list)) else None
        # Extract prefLabel/name strings from qualifications subtree.
        found: list[str] = []
        for node in _walk(quals):
            if isinstance(node, dict):
                for k in ("prefLabel", "name"):
                    v = node.get(k)
                    v = _nuxt_resolve_ref(nuxt, v, str)
                    if isinstance(v, str) and v.strip():
                        found.append(_clean_ws(v))
            elif isinstance(node, str):
                # Sometimes skills may be plain strings.
                if 0 < len(node.strip()) <= 60:
                    found.append(_clean_ws(node))
        # De-dupe preserving order.
        seen = set()
        for s_ in found:
            if s_.lower() in seen:
                continue
            seen.add(s_.lower())
            skills.append(s_)
        # Guardrail: if qualification scrape seems noisy, fall back to DOM.
        # (We only accept if it contains at least 1 skill and doesn't look like prose.)
        if any(len(x) > 30 for x in skills):
            skills = []
    if not skills:
        skills = _dom_skills()
    _set(out, "skills", skills)

    # payment_verified
    payment_verified: Optional[bool] = None
    if isinstance(nuxt_buyer, dict):
        pv = nuxt_buyer.get("isPaymentMethodVerified")
        pv = _nuxt_resolve_ref(nuxt, pv, bool)
        if isinstance(pv, bool):
            payment_verified = pv
    if payment_verified is None:
        payment_verified = _dom_payment_verified()
    _set(out, "payment_verified", payment_verified)

    # client_* fields
    client_location = None
    client_spent = None
    client_hours = None
    client_member_since = None

    if isinstance(nuxt_buyer, dict):
        # location
        loc = nuxt_buyer.get("location")
        loc = _nuxt_resolve_ref(nuxt, loc, dict)
        loc = _nuxt_resolve_deep(nuxt, loc) if isinstance(loc, dict) else None
        if isinstance(loc, dict):
            country = loc.get("country")
            city = loc.get("city")
            country = _nuxt_resolve_ref(nuxt, country, str)
            city = _nuxt_resolve_ref(nuxt, city, str)
            if isinstance(country, str) and country.strip():
                if isinstance(city, str) and city.strip():
                    client_location = f"{_clean_ws(country)}, {_clean_ws(city)}"
                else:
                    client_location = _clean_ws(country)

        # spent/hours
        stats = nuxt_buyer.get("stats")
        stats = _nuxt_resolve_ref(nuxt, stats, dict)
        stats = _nuxt_resolve_deep(nuxt, stats) if isinstance(stats, dict) else None
        if isinstance(stats, dict):
            # totalCharges can be dict with amount
            tc = stats.get("totalCharges")
            tc = _nuxt_resolve_ref(nuxt, tc, dict)
            tc = _nuxt_resolve_deep(nuxt, tc) if isinstance(tc, dict) else None
            if isinstance(tc, dict):
                amt = tc.get("amount")
                if isinstance(amt, int):
                    resolved = _nuxt_resolve_ref(nuxt, amt, (int))
                    amt = resolved if isinstance(resolved, (int, float)) else amt
                if isinstance(amt, (int, float)):
                    client_spent = float(amt)
            hc = stats.get("hoursCount")
            if isinstance(hc, int):
                resolved = _nuxt_resolve_ref(nuxt, hc, (int))
                hc = resolved if isinstance(resolved, (int, float)) else hc
            if isinstance(hc, (int, float)):
                client_hours = float(hc)

        # member since
        cd = nuxt_buyer.get("contractDate")
        cd = _nuxt_resolve_ref(nuxt, cd, str)
        if isinstance(cd, str) and cd.strip():
            # ISO-like string in samples.
            try:
                client_member_since = datetime.fromisoformat(cd.replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                client_member_since = None

    # DOM fallbacks (data-qa)
    if client_location is None:
        client_location = _dom_client_location()
    if client_spent is None:
        client_spent = _dom_client_spent()
    if client_hours is None:
        client_hours = _dom_client_hours()
    if client_member_since is None:
        client_member_since = _dom_client_member_since()

    _set(out, "client_location", client_location)
    _set(out, "client_spent", client_spent)
    _set(out, "client_hours", client_hours)
    _set(out, "client_member_since", client_member_since)

    return out


