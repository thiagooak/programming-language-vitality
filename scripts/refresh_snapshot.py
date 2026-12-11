#!/usr/bin/env python3
"""Extend a pinned public GitHub snapshot without replacing published data."""

import argparse
import datetime as dt
import email.utils
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import render_paper as paper

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
LANGUAGES = dict(zip(paper.LANGUAGES, ("Clojure", "Elixir", "OCaml", "Zig")))
SECOND = dt.timedelta(seconds=1)
API = "https://api.github.com/search/repositories"


class RefreshError(Exception):
    pass


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value):
    if not isinstance(value, str) or not paper.CREATED.fullmatch(value):
        raise RefreshError("Invalid GitHub creation timestamp.")
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise RefreshError("Invalid GitHub creation timestamp.") from exc


def day(value):
    if not isinstance(value, str) or not paper.SNAPSHOT.fullmatch(value):
        raise RefreshError("Dates must be YYYY-MM-DD UTC.")
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise RefreshError("Dates must be valid UTC calendar dates.") from exc


def start_of(value):
    return dt.datetime.combine(value, dt.time(), tzinfo=UTC)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def atomic_bytes(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".window-", delete=False) as f:
        tmp = Path(f.name)
        f.write(payload)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        return None


def retry_delay(headers, attempt, now=time.time):
    delays = [2 ** attempt]
    if headers:
        raw = headers.get("Retry-After")
        if raw:
            try:
                delays.append(float(raw))
            except ValueError:
                try:
                    delays.append(email.utils.parsedate_to_datetime(raw).timestamp() - now())
                except (TypeError, ValueError, OverflowError):
                    pass
        if headers.get("X-RateLimit-Remaining") == "0":
            try:
                delays.append(float(headers["X-RateLimit-Reset"]) - now() + 1)
            except (KeyError, ValueError):
                pass
    delay = max(delays)
    if delay > 180:
        raise RefreshError("GitHub's rate limit needs a longer wait; rerun to resume from cache.")
    return delay


class GitHubSearch:
    def __init__(self, token, sleep=time.sleep, clock=time.monotonic, opener=None):
        self.token = token
        self.sleep = sleep
        self.clock = clock
        self.last_request = float("-inf")
        self.opener = opener or urllib.request.build_opener(NoRedirect).open

    def __call__(self, query):
        url = API + "?" + urllib.parse.urlencode({"q": query, "per_page": 100})
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self.token,
            "User-Agent": "programming-language-vitality-refresh",
        })
        for attempt in range(5):
            wait = 2.1 - (self.clock() - self.last_request)
            if wait > 0:
                self.sleep(wait)
            self.last_request = self.clock()
            headers = None
            try:
                with self.opener(request, timeout=30) as reply:
                    return json.load(reply), 'rel="next"' in reply.headers.get("Link", "")
            except urllib.error.HTTPError as exc:
                headers = exc.headers
                limited = exc.code == 429 or (exc.code == 403 and headers and (
                    headers.get("Retry-After") or headers.get("X-RateLimit-Remaining") == "0"
                    or "secondary rate limit" in exc.read(2048).decode("utf-8", "ignore").lower()
                ))
                if not (limited or exc.code in (500, 502, 503, 504)) or attempt == 4:
                    raise RefreshError(f"GitHub search failed (HTTP {exc.code}); rerun to resume if transient.") from None
            except (OSError, ValueError):
                if attempt == 4:
                    raise RefreshError("GitHub search failed after five attempts; rerun to resume.") from None
            self.sleep(retry_delay(headers, attempt + 1))
        raise AssertionError("unreachable")


def credentials():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        return subprocess.check_output(["gh", "auth", "token", "--hostname", "github.com"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        raise RefreshError("Set GITHUB_TOKEN or sign in to github.com with gh before refreshing.") from None


def normalize(row, lang):
    if not isinstance(row, dict) or row.get("private") is not False or row.get("fork") is not False:
        raise RefreshError("Search returned a row not confirmed to be public and non-fork.")
    if row.get("language") != LANGUAGES[lang]:
        raise RefreshError("Search returned a repository with a different primary language.")
    try:
        owner = row["owner"]
        return {
            "id": row["id"], "full_name": row["full_name"], "description": row.get("description"),
            "is_fork": row["fork"], "is_archived": row["archived"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "pushed_at": row["pushed_at"], "size": row["size"],
            "stargazers_count": row["stargazers_count"], "language": row["language"],
            "owner_id": owner["id"], "owner_login": owner["login"], "owner_type": owner["type"],
        }
    except (KeyError, TypeError) as exc:
        raise RefreshError("A GitHub repository is missing normalized fields.") from exc


def validate_window(rows, lang, begin, end):
    if not isinstance(rows, list):
        raise RefreshError("Invalid cached or fetched row list.")
    unique = {}
    for row in rows:
        if not isinstance(row, dict) or not paper.REQUIRED.issubset(row):
            raise RefreshError("A repository is missing required fields.")
        if row["language"] != LANGUAGES[lang] or row.get("is_fork") is not False:
            raise RefreshError("Window contains an unexpected language or a fork.")
        repo_id = row["id"]
        if (type(repo_id) is not int or repo_id <= 0 or not isinstance(row.get("owner_login"), str)
                or not row["owner_login"] or type(row.get("owner_id")) is not int or row["owner_id"] <= 0
                or not isinstance(row.get("owner_type"), str) or not row["owner_type"]):
            raise RefreshError("Window contains an invalid repository or owner identity.")
        if not begin <= parse_iso(row["created_at"]) < end:
            raise RefreshError("Search returned a repository outside its window.")
        if repo_id in unique and unique[repo_id] != row:
            raise RefreshError("Search returned conflicting rows for the same repository ID.")
        unique[repo_id] = row
    return [unique[k] for k in sorted(unique)]


def window_path(cache, begin, end):
    return cache / (iso(begin).replace(":", "") + "--" + iso(end).replace(":", "") + ".json")


def collect_window(lang, begin, end, cache, search):
    """Return complete window leaves; cache both validated leaves and split decisions."""
    cache.mkdir(parents=True, exist_ok=True)
    path = window_path(cache, begin, end)
    identity = {"schema": 1, "language": lang, "start_utc": iso(begin), "end_exclusive_utc": iso(end)}
    if path.exists():
        try:
            entry = json.loads(path.read_bytes())
        except (OSError, ValueError) as exc:
            raise RefreshError(f"Invalid cache entry {path.name}; preserve or move it before retrying.") from exc
        if not isinstance(entry, dict) or any(entry.get(k) != v for k, v in identity.items()):
            raise RefreshError(f"Cache entry {path.name} does not match this window.")
    else:
        query = f"language:{LANGUAGES[lang]} is:public created:{iso(begin)}..{iso(end - SECOND)}"
        for attempt in range(3):
            reply, has_next = search(query)
            if not isinstance(reply, dict) or type(reply.get("total_count")) is not int or reply["total_count"] < 0:
                raise RefreshError("GitHub returned invalid search metadata.")
            if has_next or reply["total_count"] > 100:
                entry = {**identity, "kind": "split"}
                break
            if reply.get("incomplete_results") is False and isinstance(reply.get("items"), list):
                rows = validate_window([normalize(r, lang) for r in reply["items"]], lang, begin, end)
                if len(reply["items"]) > 100 or len(reply["items"]) > reply["total_count"]:
                    raise RefreshError("GitHub search returned inconsistent page counts.")
                entry = {**identity, "kind": "leaf", "reported": reply["total_count"],
                         "returned": len(reply["items"]), "rows": rows}
                break
            if attempt == 2:
                if end - begin <= SECOND:
                    raise RefreshError("GitHub did not return a complete one-second window.")
                entry = {**identity, "kind": "split"}
        if entry["kind"] == "split" and end - begin <= SECOND:
            raise RefreshError("A single second exceeded GitHub search limits; refusing partial coverage.")
        if entry["kind"] == "leaf":
            entry["rows_sha256"] = digest(encoded(entry["rows"]))
        atomic_bytes(path, encoded(entry))
    if entry.get("kind") == "split":
        left = int((end - begin).total_seconds()) // 2
        if not left:
            raise RefreshError("Cannot split a one-second search window.")
        middle = begin + left * SECOND
        return collect_window(lang, begin, middle, cache, search) + collect_window(lang, middle, end, cache, search)
    if entry.get("kind") != "leaf":
        raise RefreshError(f"Unknown cache entry type in {path.name}.")
    rows = validate_window(entry.get("rows"), lang, begin, end)
    if rows != entry["rows"] or digest(encoded(rows)) != entry.get("rows_sha256"):
        raise RefreshError(f"Cached row checksum mismatch in {path.name}.")
    n, reported = entry.get("returned"), entry.get("reported")
    if type(n) is not int or type(reported) is not int or not len(rows) <= n <= reported <= 100:
        raise RefreshError(f"Invalid cached result counts in {path.name}.")
    return [({**identity, "github_reported": reported, "github_returned": n,
              "normalized_rows": len(rows), "cache_sha256": digest(path.read_bytes())}, rows)]


def refresh(root, base, through, output, cache, search, today=None, base_sha256=None):
    parent, _, parent_digest = paper.snapshot_source(root, base, base_sha256)
    parent_id = parent["snapshot_id"]
    base_date, through_date = day(parent_id), day(through)
    today = today or dt.datetime.now(UTC).date()
    if not base_date < through_date < today:
        raise RefreshError("THROUGH must be after the base snapshot and before today (last fully elapsed UTC day).")
    first, finish = start_of(base_date + dt.timedelta(days=1)), start_of(through_date + dt.timedelta(days=1))
    dest = output / through
    if dest.exists() or dest.is_symlink():
        raise RefreshError(f"{dest} already exists; snapshots are never overwritten.")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=output) as tmp:
        work = Path(tmp)
        paper.materialize_snapshot(root, base, work / "base", parent_digest)
        pack = work / "bundle"
        (pack / "data").mkdir(parents=True)
        manifest = {
            "schema_version": 2, "snapshot_id": through, "cutoff_exclusive_utc": finish.date().isoformat(),
            "base_snapshot_id": parent_id, "base_manifest_sha256": parent_digest,
            "source": "GitHub REST repository search; public non-forks with a matching primary language.",
            "refresh_start_utc": iso(first), "archives": {},
        }
        seen_new = set()
        for lang in LANGUAGES:
            original = json.loads((work / "base" / f"{lang}.json").read_bytes())["repos"]
            old_ids = {r["id"] for r in original}
            new, coverage, cursor = [], [], first
            while cursor < finish:
                stop = min(finish, cursor + dt.timedelta(days=7))
                leaves = collect_window(lang, cursor, stop, cache / f"{parent_id}-{parent_digest[:12]}--{through}" / lang, search)
                for meta, rows in leaves:
                    if meta["start_utc"] != iso(cursor):
                        raise RefreshError(f"{lang}: gap or overlap in verified collection windows.")
                    cursor = parse_iso(meta["end_exclusive_utc"])
                    for row in rows:
                        if row["id"] in old_ids or row["id"] in seen_new:
                            raise RefreshError("Duplicate ID across date windows or language results.")
                        seen_new.add(row["id"])
                        new.append(row)
                    coverage.append(meta)
                if cursor != stop:
                    raise RefreshError(f"{lang}: collection window did not reach its requested boundary.")
            payload = encoded({"repos": original + sorted(new, key=lambda r: r["id"])})
            member = f"{lang}.json"
            archive = pack / "data" / f"{member}.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr(zipfile.ZipInfo(member), payload, compress_type=zipfile.ZIP_DEFLATED)
            manifest["archives"][lang] = {
                "archive_sha256": digest(archive.read_bytes()), "json_sha256": digest(payload),
                "json_bytes": len(payload), "rows": len(original) + len(new),
                "new_rows": len(new), "windows": coverage,
            }
            print(f"{lang}: {len(new):,} new rows, {len(coverage)} verified windows", flush=True)
        (pack / "manifest.json").write_bytes(encoded(manifest))
        if dest.exists() or dest.is_symlink():
            raise RefreshError("Snapshot was created by another run; leaving it unchanged.")
        pack.rename(dest)
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--through", required=True)
    p.add_argument("--base", default="2026-12-10")
    p.add_argument("--output", type=Path, default=ROOT / "build" / "snapshots")
    p.add_argument("--cache", type=Path, default=ROOT / "build" / "refresh-cache")
    p.add_argument("--base-manifest-sha256")
    args = p.parse_args()
    try:
        if not day(args.through) < dt.datetime.now(UTC).date():
            raise RefreshError("THROUGH must be after BASE and must be a fully elapsed UTC date.")
        # Resolve credentials only when the first uncached search is needed.
        client = None
        def search(query):
            nonlocal client
            if client is None:
                client = GitHubSearch(credentials())
            return client(query)
        result = refresh(ROOT, args.base, args.through, args.output, args.cache, search, base_sha256=args.base_manifest_sha256)
    except (RefreshError, paper.SnapshotError, OSError, ValueError) as exc:
        print(f"refresh: {exc}", file=sys.stderr)
        return 1
    print(f"Sealed local snapshot: {result / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
