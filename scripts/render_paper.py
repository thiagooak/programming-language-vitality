#!/usr/bin/env python3
"""Verify a checked-in snapshot and render a local paper without fetching inputs."""

import argparse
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
REQUIRED = {"id", "language", "owner_type", "owner_login", "created_at", "updated_at", "pushed_at"}


class SnapshotError(Exception):
    pass


def load_manifest(root, snapshot):
    if not SNAPSHOT.fullmatch(snapshot):
        raise SnapshotError("Snapshot must be a YYYY-MM-DD UTC date.")
    try:
        last_day = dt.date.fromisoformat(snapshot)
        manifest = json.loads((root / "snapshots" / f"{snapshot}.json").read_text(encoding="utf-8"))
        cutoff = (last_day + dt.timedelta(days=1)).isoformat()
    except (OSError, OverflowError, ValueError) as exc:
        raise SnapshotError(f"Cannot read snapshot {snapshot}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise SnapshotError("Expected snapshot manifest schema version 1.")
    if manifest.get("snapshot_id") != snapshot or manifest.get("cutoff_exclusive_utc") != cutoff:
        raise SnapshotError("Manifest date or exclusive UTC cutoff does not match the snapshot ID.")
    archives = manifest.get("archives")
    if not isinstance(archives, dict) or set(archives) != set(LANGUAGES):
        raise SnapshotError("Manifest must pin exactly the four study language archives.")
    for name, raw in archives.items():
        if not isinstance(raw, dict):
            raise SnapshotError(f"{name}: invalid archive metadata.")
        for field in ("archive_sha256", "json_sha256"):
            if not isinstance(raw.get(field), str) or not SHA256.fullmatch(raw[field]):
                raise SnapshotError(f"{name}: invalid {field}.")
        for field in ("json_bytes", "rows"):
            if type(raw.get(field)) is not int or raw[field] <= 0:
                raise SnapshotError(f"{name}: {field} must be a positive integer.")
    return manifest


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
    if max_day != last_day:
        raise SnapshotError(f"{name}: snapshot does not reach {last_day} UTC.")


def materialize_snapshot(root, snapshot, destination):
    manifest = load_manifest(root, snapshot)
    destination.mkdir(parents=True, exist_ok=True)
    for name in LANGUAGES:
        spec = manifest["archives"][name]
        member = f"{name}.json"
        path = root / "data" / f"{member}.zip"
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
        validate_rows(payload, name, spec, snapshot)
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


def build(root, snapshot, quarto="quarto", verify_only=False):
    with tempfile.TemporaryDirectory(prefix="vitality-paper-") as scratch:
        stage = Path(scratch)
        manifest = materialize_snapshot(root, snapshot, stage / "data")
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
        result = root / "build" / "paper" / snapshot / "report.pdf"
        publish_pdf(stage / "report.pdf", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--quarto", default="quarto")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        path = build(ROOT, args.snapshot, args.quarto, args.verify_only)
    except (SnapshotError, OSError) as exc:
        print(f"paper: {exc}", file=sys.stderr)
        return 1
    if path is not None:
        print(f"Rendered {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
