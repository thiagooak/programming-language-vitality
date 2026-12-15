#!/usr/bin/env python3
"""Verify a checked-in snapshot and render a local paper without fetching inputs."""

import argparse
import bisect
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("clojure", "elixir", "ocaml", "zig")
GITHUB_CREDENTIALS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")
SHA256 = re.compile(r"[0-9a-f]{64}")
SNAPSHOT = re.compile(r"\d{4}-\d{2}-\d{2}")
CREATED = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
REQUIRED = {"id", "language", "owner_type", "owner_id", "owner_login", "created_at", "updated_at", "pushed_at"}


class SnapshotError(Exception):
    pass


def snapshot_date(value):
    if not isinstance(value, str) or not SNAPSHOT.fullmatch(value):
        raise SnapshotError("Snapshot must be a YYYY-MM-DD UTC date.")
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise SnapshotError("Snapshot must be a valid calendar date.") from exc


def timestamp(value):
    if not isinstance(value, str) or not CREATED.fullmatch(value):
        raise SnapshotError("Coverage timestamps must be expressed in UTC.")
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise SnapshotError("Invalid coverage timestamp.") from exc


def validate_coverage(manifest, cutoff):
    base = snapshot_date(manifest.get("base_snapshot_id"))
    base_digest = manifest.get("base_manifest_sha256")
    if base >= snapshot_date(manifest["snapshot_id"]) or not isinstance(base_digest, str) or not SHA256.fullmatch(base_digest):
        raise SnapshotError("Invalid or missing base snapshot identity.")
    begin = dt.datetime.combine(base + dt.timedelta(days=1), dt.time())
    finish = dt.datetime.combine(dt.date.fromisoformat(cutoff), dt.time())
    if timestamp(manifest.get("refresh_start_utc")) != begin:
        raise SnapshotError("Bundle collection does not start after the base snapshot.")
    for name, spec in manifest["archives"].items():
        last = begin
        windows = spec.get("windows")
        new = spec.get("new_rows")
        if not isinstance(windows, list) or not windows or type(new) is not int or not 0 <= new <= spec["rows"]:
            raise SnapshotError(f"{name}: missing window coverage or invalid new row count.")
        seen = 0
        for window in windows:
            if not isinstance(window, dict) or window.get("schema") != 1 or window.get("language") != name:
                raise SnapshotError(f"{name}: invalid collection window identity.")
            start = timestamp(window.get("start_utc"))
            end = timestamp(window.get("end_exclusive_utc"))
            if start != last or not start < end <= finish:
                raise SnapshotError(f"{name}: gap, overlap, or out-of-bounds collection window.")
            counts = [window.get(k) for k in ("normalized_rows", "github_returned", "github_reported")]
            cache_digest = window.get("cache_sha256")
            if (any(type(n) is not int for n in counts) or not 0 <= counts[0] <= counts[1] <= counts[2] <= 100
                    or not isinstance(cache_digest, str) or not SHA256.fullmatch(cache_digest)):
                raise SnapshotError(f"{name}: invalid window counts or cache fingerprint.")
            seen += counts[0]
            last = end
        if last != finish or seen != new:
            raise SnapshotError(f"{name}: incomplete coverage or inconsistent new-row counts.")


def snapshot_source(root, reference, expected_sha256=None):
    committed = bool(SNAPSHOT.fullmatch(reference))
    if committed:
        snapshot_date(reference)
        manifest_path = root / "snapshots" / f"{reference}.json"
        archive_dir = root / "data"
    else:
        manifest_path = Path(reference)
        if manifest_path.name != "manifest.json":
            raise SnapshotError("Snapshot must be a YYYY-MM-DD UTC date or a path to a bundle manifest.json.")
        archive_dir = manifest_path.parent / "data"
    try:
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise SnapshotError(f"Cannot read snapshot {reference}: {exc}") from exc
    checksum = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and checksum != expected_sha256:
        raise SnapshotError("Manifest SHA-256 mismatch.")
    version = 1 if committed else 2
    if not isinstance(manifest, dict) or manifest.get("schema_version") != version:
        raise SnapshotError(f"Expected snapshot manifest schema version {version}.")
    snapshot = manifest.get("snapshot_id")
    try:
        cutoff = (snapshot_date(snapshot) + dt.timedelta(days=1)).isoformat()
    except OverflowError as exc:
        raise SnapshotError("Snapshot date is outside the supported range.") from exc
    if (committed and snapshot != reference) or manifest.get("cutoff_exclusive_utc") != cutoff:
        raise SnapshotError("Manifest date or exclusive UTC cutoff does not match the snapshot ID.")
    archives = manifest.get("archives")
    if not isinstance(archives, dict) or set(archives) != set(LANGUAGES):
        raise SnapshotError("Manifest must pin exactly the four study language archives.")
    for name, spec in archives.items():
        if not isinstance(spec, dict):
            raise SnapshotError(f"{name}: invalid archive metadata.")
        for field in ("archive_sha256", "json_sha256"):
            if not isinstance(spec.get(field), str) or not SHA256.fullmatch(spec[field]):
                raise SnapshotError(f"{name}: invalid {field}.")
        for field in ("json_bytes", "rows"):
            if type(spec.get(field)) is not int or spec[field] <= 0:
                raise SnapshotError(f"{name}: {field} must be a positive integer.")
    if version == 2:
        validate_coverage(manifest, cutoff)
    return manifest, archive_dir, checksum


def load_manifest(root, snapshot):
    return snapshot_source(root, snapshot)[0]


def sha256_stream(f):
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def validate_rows(payload, name, spec, last_day):
    try:
        content = json.loads(payload)
    except (UnicodeError, ValueError) as exc:
        raise SnapshotError(f"{name}: invalid JSON: {exc}") from exc
    rows = content.get("repos") if isinstance(content, dict) else None
    if not isinstance(rows, list) or len(rows) != spec["rows"]:
        raise SnapshotError(f"{name}: JSON repository count does not match the manifest.")
    ids = set()
    max_day = ""
    windows = spec.get("windows", [])
    first = [w["start_utc"] for w in windows]
    window_counts = [0] * len(windows)
    for row in rows:
        if not isinstance(row, dict) or not REQUIRED.issubset(row):
            raise SnapshotError(f"{name}: a repository is missing required fields.")
        if type(row["id"]) is not int or row["id"] <= 0 or row["id"] in ids:
            raise SnapshotError(f"{name}: invalid or duplicate repository ID.")
        ids.add(row["id"])
        created = row["created_at"]
        if not isinstance(created, str) or not CREATED.fullmatch(created) or created[:10] > last_day:
            raise SnapshotError(f"{name}: invalid creation timestamp or data after the snapshot date.")
        max_day = max(max_day, created[:10])
        if first and created >= first[0]:
            slot = bisect.bisect_right(first, created) - 1
            if created >= windows[slot]["end_exclusive_utc"]:
                raise SnapshotError(f"{name}: record is outside its declared window.")
            window_counts[slot] += 1
    if windows and window_counts != [w["normalized_rows"] for w in windows]:
        raise SnapshotError(f"{name}: archive rows do not match per-window counts.")
    if not windows and max_day != last_day:
        raise SnapshotError(f"{name}: snapshot does not reach {last_day} UTC.")


def materialize_snapshot(root, snapshot, destination, expected_sha256=None):
    manifest, archive_dir, checksum = snapshot_source(root, snapshot, expected_sha256)
    print(f"Snapshot {manifest['snapshot_id']}; manifest SHA-256 {checksum}", flush=True)
    destination.mkdir(parents=True, exist_ok=True)
    for name in LANGUAGES:
        spec = manifest["archives"][name]
        member = f"{name}.json"
        path = archive_dir / f"{member}.zip"
        try:
            with path.open("rb") as archive:
                if sha256_stream(archive) != spec["archive_sha256"]:
                    raise SnapshotError(f"{path.name}: archive SHA-256 mismatch.")
                archive.seek(0)
                with zipfile.ZipFile(archive) as z:
                    if z.namelist() != [member]:
                        raise SnapshotError(f"{path.name}: expected exactly the member {member}.")
                    if z.getinfo(member).file_size != spec["json_bytes"]:
                        raise SnapshotError(f"{member}: uncompressed size mismatch.")
                    payload = z.read(member)
        except (OSError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
            raise SnapshotError(f"Cannot unpack {path.name}: {exc}") from exc
        if hashlib.sha256(payload).hexdigest() != spec["json_sha256"]:
            raise SnapshotError(f"{member}: content SHA-256 mismatch.")
        validate_rows(payload, name, spec, manifest["snapshot_id"])
        # Do not extract paths from the archive; write the expected filename only.
        (destination / member).write_bytes(payload)
        print(f"Verified {member}: {spec['rows']:,} repositories", flush=True)
    return manifest


def publish_pdf(source, destination):
    with source.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise SnapshotError("Quarto did not produce a valid PDF output.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".report-", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copyfile(source, tmp_path)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, destination)
    finally:
        tmp_path.unlink(missing_ok=True)


def build(root, snapshot, quarto="quarto", verify_only=False, expected_sha256=None):
    with tempfile.TemporaryDirectory(prefix="vitality-paper-") as scratch:
        stage = Path(scratch)
        manifest = materialize_snapshot(root, snapshot, stage / "data", expected_sha256)
        if verify_only:
            return None
        for name in ("report.qmd", "base.R"):
            shutil.copyfile(root / name, stage / name)
        env = os.environ.copy()
        for key in GITHUB_CREDENTIALS:
            env.pop(key, None)
        env.update(TZ="UTC", VITALITY_SNAPSHOT_CUTOFF=manifest["cutoff_exclusive_utc"])
        try:
            subprocess.run([quarto, "render", "report.qmd", "--to", "pdf"], cwd=stage, env=env, check=True)
        except FileNotFoundError as exc:
            raise SnapshotError("Quarto not found. Install it or set QUARTO to its executable path.") from exc
        except subprocess.CalledProcessError as exc:
            raise SnapshotError(f"Quarto exited with status {exc.returncode}; the previous output was not replaced.") from exc
        result = root / "build" / "paper" / manifest["snapshot_id"] / "report.pdf"
        publish_pdf(stage / "report.pdf", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--quarto", default="quarto")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--manifest-sha256", help="Expected SHA-256 for a downloaded manifest")
    args = parser.parse_args()
    try:
        path = build(ROOT, args.snapshot, args.quarto, args.verify_only, args.manifest_sha256)
    except (SnapshotError, OSError) as exc:
        print(f"paper: {exc}", file=sys.stderr)
        return 1
    if path is not None:
        print(f"Rendered {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
