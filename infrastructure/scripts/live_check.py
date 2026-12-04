"""CareerPilot Phase 5 live check — run on any machine with normal internet access.

    pip install httpx fastembed
    python infrastructure/scripts/live_check.py            # add --no-embed to skip the model download
    (optional) set ADZUNA_APP_ID / ADZUNA_APP_KEY env vars to include Adzuna

Read-only: one small request per provider/board (respects Remotive's ~4/day limit). It prints a
REPORT block; paste that back to Claude. Nothing is written anywhere.
"""

from __future__ import annotations

import os
import sys
import time

import httpx

UA = {"User-Agent": "CareerPilot live check (read-only)", "Accept": "application/json"}

# Field names the connectors in backend/app/integrations/jobs/*.py rely on.
EXPECT = {
    "remotive": {"id", "url", "title", "company_name", "category", "job_type", "publication_date",
                 "candidate_required_location", "salary", "description"},
    "arbeitnow": {"slug", "company_name", "title", "description", "remote", "url", "tags", "job_types",
                  "location", "created_at"},
    "greenhouse": {"id", "title", "absolute_url", "location", "content", "departments", "updated_at"},
    "lever": {"id", "text", "hostedUrl", "categories", "createdAt", "workplaceType"},
    "adzuna": {"id", "title", "description", "redirect_url", "created", "company", "location"},
}
# Candidate boards to probe (existence and India/remote roles are checked, not assumed).
GREENHOUSE_CANDIDATES = ["razorpay", "groww", "postman", "browserstack", "rubrik", "databricks", "stripe",
                         "gitlab", "anthropic", "figma", "airbnb", "coinbase"]
LEVER_CANDIDATES = ["cred", "meesho", "zeta", "paytm", "atlan", "sprinklr", "leverdemo", "palantir", "spotify"]
INDIA = ("india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "chennai", "gurugram", "gurgaon",
         "noida", "delhi", "remote")
ENG = ("engineer", "developer", "data", "machine learning", "ml", "sde", "backend", "frontend", "intern")

lines: list[str] = []


def out(s: str = "") -> None:
    print(s)
    lines.append(s)


def get(client: httpx.Client, url: str, **params):
    t = time.time()
    try:
        r = client.get(url, params=params or None)
        return r, round((time.time() - t) * 1000)
    except httpx.HTTPError as e:
        return e, round((time.time() - t) * 1000)


def fields_report(name: str, item: dict) -> str:
    have = set(item)
    missing = sorted(EXPECT[name] - have)
    return "fields OK" if not missing else f"MISSING fields: {missing}"


def relevant(title: str, location: str) -> bool:
    t, l = title.lower(), (location or "").lower()
    return any(w in t for w in ENG) and any(w in l for w in INDIA)


def main() -> None:
    embed = "--no-embed" not in sys.argv
    out("=== CAREERPILOT LIVE CHECK REPORT ===")
    out(f"python {sys.version.split()[0]}, httpx {httpx.__version__}")
    with httpx.Client(timeout=20, headers=UA, follow_redirects=True) as c:
        # 1+2. Connectivity and contracts
        r, ms = get(c, "https://remotive.com/api/remote-jobs", category="software-dev", limit=5)
        if isinstance(r, httpx.Response) and r.status_code == 200:
            jobs = r.json().get("jobs", [])
            out(f"remotive: 200 ({ms} ms), {len(jobs)} jobs, {fields_report('remotive', jobs[0]) if jobs else 'no jobs'}")
            if jobs:
                out(f"  sample: job_type={jobs[0].get('job_type')!r} location={jobs[0].get('candidate_required_location')!r} "
                    f"salary={jobs[0].get('salary')!r} has_tags={'tags' in jobs[0]}")
        else:
            out(f"remotive: FAILED {r if not isinstance(r, httpx.Response) else r.status_code}")

        r, ms = get(c, "https://www.arbeitnow.com/api/job-board-api")
        if isinstance(r, httpx.Response) and r.status_code == 200:
            d = r.json()
            jobs = d.get("data", [])
            out(f"arbeitnow: 200 ({ms} ms), {len(jobs)} jobs/page, links.next={'yes' if (d.get('links') or {}).get('next') else 'no'}, "
                f"{fields_report('arbeitnow', jobs[0]) if jobs else 'no jobs'}")
            if jobs:
                out(f"  sample: created_at={jobs[0].get('created_at')!r} job_types={jobs[0].get('job_types')!r}")
        else:
            out(f"arbeitnow: FAILED {r if not isinstance(r, httpx.Response) else r.status_code}")

        out("greenhouse boards (token: status, open jobs, India/remote engineering roles):")
        gh_ok = []
        for tok in GREENHOUSE_CANDIDATES:
            r, ms = get(c, f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs", content="true")
            if isinstance(r, httpx.Response) and r.status_code == 200:
                jobs = r.json().get("jobs", [])
                rel = sum(relevant(j.get("title", ""), (j.get("location") or {}).get("name", "")) for j in jobs)
                note = fields_report("greenhouse", jobs[0]) if jobs else "no jobs"
                escaped = "escaped" if jobs and "&lt;" in (jobs[0].get("content") or "") else "not escaped"
                out(f"  {tok}: 200, {len(jobs)} jobs, {rel} relevant, {note}, content {escaped}, "
                    f"has company_name={'company_name' in (jobs[0] if jobs else {})}, has first_published={'first_published' in (jobs[0] if jobs else {})}")
                if rel:
                    gh_ok.append(tok)
            else:
                out(f"  {tok}: {r.status_code if isinstance(r, httpx.Response) else type(r).__name__}")
            time.sleep(0.5)

        out("lever sites (site: status, open jobs, India/remote engineering roles):")
        lv_ok = []
        for site in LEVER_CANDIDATES:
            for host in ("https://api.lever.co", "https://api.eu.lever.co"):
                r, ms = get(c, f"{host}/v0/postings/{site}", mode="json", limit=100)
                if isinstance(r, httpx.Response) and r.status_code == 200:
                    posts = r.json()
                    rel = sum(relevant(p.get("text", ""), (p.get("categories") or {}).get("location", "")) for p in posts)
                    out(f"  {site} ({host.split('//')[1]}): 200, {len(posts)} jobs, {rel} relevant, "
                        f"{fields_report('lever', posts[0]) if posts else 'no jobs'}, "
                        f"salaryRange present={any(p.get('salaryRange') for p in posts)}")
                    if rel:
                        lv_ok.append(site)
                    break
            else:
                out(f"  {site}: not found on either instance")
            time.sleep(0.5)

        aid, akey = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
        if aid and akey:
            r, ms = get(c, "https://api.adzuna.com/v1/api/jobs/in/search/1", app_id=aid, app_key=akey,
                        what="python developer", where="bangalore", results_per_page=5,
                        **{"content-type": "application/json"})
            if isinstance(r, httpx.Response) and r.status_code == 200:
                res = r.json().get("results", [])
                out(f"adzuna (in): 200 ({ms} ms), count={r.json().get('count')}, "
                    f"{fields_report('adzuna', res[0]) if res else 'no results'}")
                if res:
                    out(f"  sample: salary_is_predicted={res[0].get('salary_is_predicted')!r} "
                        f"contract_time={res[0].get('contract_time')!r} description_len={len(res[0].get('description', ''))}")
            else:
                out(f"adzuna: FAILED {r.status_code if isinstance(r, httpx.Response) else r}")
        else:
            out("adzuna: skipped (set ADZUNA_APP_ID and ADZUNA_APP_KEY to include)")

    out(f"suggested GREENHOUSE_BOARDS={','.join(gh_ok)}")
    out(f"suggested LEVER_COMPANIES={','.join(lv_ok)}")

    if embed:
        out("embedding model (fastembed, sentence-transformers/all-MiniLM-L6-v2):")
        try:
            from fastembed import TextEmbedding

            t = time.time()
            m = TextEmbedding(model_name="sentence-transformers/all-MiniLM-L6-v2")
            load = time.time() - t
            texts = ["cloud infrastructure automation", "DevOps engineer: Kubernetes, Terraform, CI/CD pipelines",
                     "Business development associate for clinic partnerships"]
            v = [list(x) for x in m.embed(texts)]

            def cos(a, b):
                return sum(x * y for x, y in zip(a, b, strict=True)) / (
                    (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5))

            out(f"  loaded in {load:.1f}s, dim={len(v[0])}, sim(related)={cos(v[0], v[1]):.3f}, "
                f"sim(unrelated)={cos(v[0], v[2]):.3f}")
        except Exception as e:  # noqa: BLE001
            out(f"  FAILED: {type(e).__name__}: {str(e)[:200]}")
    out("=== END REPORT ===")


if __name__ == "__main__":
    main()
