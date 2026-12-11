#!/usr/bin/env python3
"""Issue #4: departure sensitivity and optional read-only public commit audit."""
import argparse
import bisect
import calendar
import collections
import concurrent.futures
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NamedTuple

LANGS = ("Clojure", "Elixir", "OCaml", "Zig")
WINDOWS = (6, 12, 24)
VARIANTS = ("all", "no_forks", "no_singletons", "no_forks_or_singletons")
LOOKUP = "https://api.github.com"
SEED = "vitality-issue-4-audit-v1"


class Repo(NamedTuple):
    date: dt.date
    id: int
    owner_id: int
    login: str
    fork: bool


def months_after(date, months):
    year, month = divmod(date.year * 12 + date.month - 1 + months, 12)
    return dt.date(year, month + 1, min(date.day, calendar.monthrange(year, month + 1)[1]))


def read_snapshot(path, cutoff):
    records = {lang: [] for lang in LANGS}
    ids = set()
    fingerprints = {}
    for lang in LANGS:
        source = path / (lang.lower() + ".json")
        payload = source.read_bytes()
        fingerprints[source.name] = hashlib.sha256(payload).hexdigest()
        for row in json.loads(payload)["repos"]:
            if row["owner_type"] != "User" or row["language"] not in LANGS:
                continue
            date = dt.date.fromisoformat(row["created_at"][:10])
            if date >= cutoff:
                continue
            key = (row["language"], int(row["id"]))
            if key in ids:
                raise ValueError("Duplicate repository IDs in normalized data")
            ids.add(key)
            records[key[0]].append(
                Repo(date, key[1], int(row["owner_id"]), row["owner_login"], row["is_fork"])
            )
    for lang, rows in records.items():
        if not rows or max(r.date for r in rows) != cutoff - dt.timedelta(days=1):
            raise ValueError(f"{lang} input does not reach the pinned snapshot end")
    return records, fingerprints


def group(rows, identity="owner_id", without_forks=False):
    grouped = collections.defaultdict(list)
    for row in rows:
        if not (without_forks and row.fork):
            grouped[getattr(row, identity)].append(row)
    return [sorted(rs) for rs in grouped.values()]


def counts(groups, year, as_of, censor_before=None, min_repos=1):
    """Consider only creations before as_of (exclusive)."""
    arrivals = departures = owners = 0
    for rows in groups:
        n = bisect.bisect_left(rows, (as_of,))
        if n < min_repos:
            continue
        first, last = rows[0].date, rows[n-1].date
        owners += int(first.year <= year <= last.year)
        arrivals += int(first.year == year)
        departures += int(last.year == year and (censor_before is None or last < censor_before))
    return arrivals, departures, owners


def csv_file(path, rows):
    with path.open("w", encoding="utf-8", newline="") as dest:
        writer = csv.DictWriter(dest, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def add_result(dest, mode, variant, year, window, lang, as_of, values):
    a, d, _ = values
    dest.append(dict(method=mode, variant=variant, year=year, follow_up_months=window,
                     language=lang, observation_end_exclusive=as_of.isoformat(),
                     arrivals=a, departures=d, replacement_rate=round(a/d, 8) if d else "",
                     threshold=("undefined" if not d else "above" if a>d else "equal" if a==d else "below")))


def sensitivity(records, cutoff):
    years = list(range(2020, months_after(cutoff, -max(WINDOWS)).year))
    if not years:
        raise ValueError("No common fully observed year")
    out = []
    for lang, rows in records.items():
        original = group(rows, "login")
        stable = group(rows)
        for year in range(2020, months_after(cutoff, -12).year):
            for mode, groups in (("paper_login_baseline", original), ("paper_stable_id_baseline", stable)):
                add_result(out, mode, "all", year, 12, lang, cutoff,
                           counts(groups, year, cutoff, months_after(cutoff, -12)))
        for variant in VARIANTS:
            selected = group(rows, without_forks="no_forks" in variant)
            minimum = 2 if "singletons" in variant else 1
            for y in years:
                for f in WINDOWS:
                    add_result(out, "fixed_snapshot", variant, y, f, lang, cutoff,
                               counts(selected, y, cutoff, months_after(cutoff, -f), minimum))
                    end = months_after(dt.date(y+1, 1, 1), f)
                    assert end <= cutoff
                    add_result(out, "year_end_vintage", variant, y, f, lang, end,
                               counts(selected, y, end, min_repos=minimum))
    return out, years


def get_public(endpoint, fields=None):
    url = LOOKUP + "/" + endpoint
    if fields:
        url += "?" + urllib.parse.urlencode(fields)
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "programming-language-vitality-research",
    })
    with urllib.request.urlopen(req, timeout=15) as reply:
        return json.load(reply), reply.headers


def audit_case(lang, row, cutoff):
    """One currently public repository per candidate. Never return identifiers."""
    start = months_after(row.date, 12).isoformat() + "T00:00:00Z"
    until = (cutoff - dt.timedelta(days=1)).isoformat() + "T23:59:59Z"
    if start >= until:
        return "window_too_short"
    try:
        repo, _ = get_public(f"repositories/{row.id}")
        if repo.get("private") is not False or repo.get("id") != row.id:
            return "repository_unavailable"
        owner = repo.get("owner", {})
        if owner.get("id") != row.owner_id:
            return "repository_transferred"
        if repo.get("language") != lang:
            return "language_changed"
        name = repo.get("full_name", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name) or not owner.get("login"):
            return "repository_unavailable"
        results, headers = get_public("repos/" + name + "/commits", {
            "author": owner["login"], "since": start, "until": until, "per_page": 30
        })
        for entry in results:
            if (entry.get("author") or {}).get("id") != row.owner_id:
                continue
            author_date = entry.get("commit", {}).get("author", {}).get("date") or ""
            committer_date = entry.get("commit", {}).get("committer", {}).get("date") or ""
            if start <= author_date <= until and start <= committer_date <= until:
                return "positive_late_public_commit"
        return "incomplete_results" if 'rel="next"' in headers.get("Link", "") else "no_match_in_repository"
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            return "rate_limited_or_forbidden"
        if exc.code == 404:
            return "repository_or_commits_unavailable"
        if exc.code == 409:
            return "repository_empty"
        return f"http_{exc.code}"
    except (urllib.error.URLError, TimeoutError, ValueError, TypeError):
        return "lookup_error"


def audit(records, cutoff, year, per_stratum):
    candidates = []
    for lang, rows in records.items():
        strata = collections.defaultdict(list)
        for history in group(rows):
            last = history[-1]
            if last.date.year != year or months_after(last.date, 12) >= cutoff:
                continue
            stratum = "single_repo" if len(history) == 1 else "multiple_repos"
            strata[stratum].append(last)
        for stratum, entries in sorted(strata.items()):
            seedkey = lambda row: hashlib.sha256(
                f"{SEED}:{year}:{lang}:{stratum}:{row.owner_id}".encode()
            ).digest()
            candidates += [(lang, stratum, row) for row in sorted(entries, key=seedkey)[:per_stratum]]
    summary = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(audit_case, lang, row, cutoff): (lang, stratum)
                   for lang, stratum, row in candidates}
        for future in concurrent.futures.as_completed(futures):
            summary[(*futures[future], future.result())] += 1
    out = []
    for lang, stratum in sorted({(lang, stratum) for lang, stratum, _ in candidates}):
        counts_here = {k[2]:v for k,v in summary.items() if k[:2] == (lang,stratum)}
        no_match = counts_here.pop("no_match_in_repository", 0)
        positive = counts_here.pop("positive_late_public_commit", 0)
        out.append(dict(language=lang, owner_stratum=stratum,
                        sample_size=positive+no_match+sum(counts_here.values()),
                        positive_late_public_commit=positive,
                        no_match_in_repository=no_match, not_evaluable=sum(counts_here.values()),
                        not_evaluable_breakdown=";".join(f"{k}:{v}" for k,v in sorted(counts_here.items()))))
    return out


def self_test():
    d = dt.date.fromisoformat
    r = lambda date,id,owner,name,fork: Repo(d(date),id,owner,name,fork)
    rows = [r("2020-03-01",1,10,"oldname",False),
            r("2021-10-01",2,10,"newname",False),
            r("2020-01-01",3,11,"other",True)]
    stable = group(rows)
    assert counts(stable, 2020, d("2021-07-01"))[:2] == (2,2)
    assert counts(stable, 2020, d("2022-01-01"))[:2] == (2,1)
    assert counts(stable, 2020, d("2022-01-01"), min_repos=2)[:2] == (1,0)
    assert counts(group(rows, without_forks=True), 2020, d("2022-01-01"))[:2] == (1,0)
    assert counts(group(rows, identity="login"), 2020, d("2022-01-01"))[:2] == (2,2)
    assert months_after(d("2024-02-29"), 12) == d("2025-02-28")
    for f in (6,12,24):
        assert counts(stable, 2020, d("2024-01-01"), months_after(d("2024-01-01"),-f))[:2] == (2,1)
    print("Self-tests passed.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--output-dir", type=Path, default=Path("analysis/issue-4"))
    p.add_argument("--cutoff", type=dt.date.fromisoformat, default=dt.date(2026,12,11))
    p.add_argument("--public-audit", action="store_true",
                   help="Read public GitHub repository and commit metadata only")
    p.add_argument("--audit-per-stratum", type=int, default=3)
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
        return
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records, signatures = read_snapshot(args.data_dir, args.cutoff)
    sensitivity_rows, years = sensitivity(records, args.cutoff)
    csv_file(args.output_dir/"sensitivity.csv", sensitivity_rows)
    meta = dict(cutoff_exclusive_utc=args.cutoff.isoformat(), common_years=years,
                input_sha256=signatures, input_rows={k:len(v) for k,v in records.items()})
    (args.output_dir/"snapshot.json").write_text(json.dumps(meta,indent=2)+"\n", encoding="utf-8")
    print(f"Wrote {len(sensitivity_rows)} aggregate sensitivity rows for {years[0]}–{years[-1]}.",
          flush=True)
    if args.public_audit:
        if args.audit_per_stratum not in range(1,4):
            p.error("choose 1–3 cases per stratum to stay within GitHub's anonymous quota")
        year = months_after(args.cutoff,-12).year-1
        audit_rows = audit(records, args.cutoff, year, args.audit_per_stratum)
        csv_file(args.output_dir/"public-audit.csv", audit_rows)
        meta.update(audit_year=year, audit_seed=SEED,
                    audit_per_stratum=args.audit_per_stratum,
                    audit_run_utc=dt.datetime.now(dt.timezone.utc).date().isoformat())
        (args.output_dir/"snapshot.json").write_text(json.dumps(meta,indent=2)+"\n", encoding="utf-8")
        print("Public audit (aggregate only):")
        for row in audit_rows:
            print(row)


if __name__ == "__main__":
    main()
