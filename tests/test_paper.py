import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import render_paper as paper


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "data").mkdir()
        (self.root / "snapshots").mkdir()
        self.snapshot = "2026-12-10"
        self.row = dict(id=1, language="Clojure", owner_type="User", owner_id=7,
                        owner_login="fixture.invalid", created_at="2026-12-10T12:00:00Z",
                        updated_at="2026-12-10T12:00:00Z", pushed_at="2026-12-10T12:00:00Z")
        self.manifest = dict(schema_version=1, snapshot_id=self.snapshot,
                             cutoff_exclusive_utc="2026-12-11", archives={})
        for language in paper.LANGUAGES:
            self.make_archive(language, [self.row])
        self.save_manifest()

    def save_manifest(self):
        (self.root / "snapshots" / f"{self.snapshot}.json").write_text(json.dumps(self.manifest))

    def make_archive(self, name, rows, member=None):
        member = member or f"{name}.json"
        path = self.root / "data" / f"{name}.json.zip"
        content = json.dumps({"repos": rows}).encode()
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(member, content)
        self.manifest["archives"][name] = dict(
            archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            json_sha256=hashlib.sha256(content).hexdigest(),
            json_bytes=len(content), rows=len(rows))

    def stage(self):
        return paper.materialize_snapshot(self.root, self.snapshot, self.root / "stage")

    def test_valid_manifest(self):
        self.assertEqual(self.stage()["cutoff_exclusive_utc"], "2026-12-11")
        self.assertTrue((self.root / "stage" / "zig.json").is_file())

    def test_tampered_or_missing_archive(self):
        path = self.root / "data" / "zig.json.zip"
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(paper.SnapshotError, "archive SHA-256 mismatch"):
            self.stage()
        path.unlink()
        with self.assertRaisesRegex(paper.SnapshotError, "Cannot unpack"):
            self.stage()

    def test_wrong_member_cannot_escape(self):
        self.make_archive("zig", [self.row], "../zig.json")
        self.save_manifest()
        with self.assertRaisesRegex(paper.SnapshotError, "expected exactly"):
            self.stage()
        self.assertFalse((self.root / "zig.json").exists())

    def test_pinned_duplicate_or_stale_data(self):
        self.make_archive("zig", [self.row, self.row])
        self.save_manifest()
        with self.assertRaisesRegex(paper.SnapshotError, "duplicate"):
            self.stage()
        self.make_archive("zig", [dict(self.row, created_at="2026-12-09T12:00:00Z")])
        self.save_manifest()
        with self.assertRaisesRegex(paper.SnapshotError, "does not reach"):
            self.stage()

    def test_manifest_rejects_wrong_cutoff_or_path(self):
        self.manifest["cutoff_exclusive_utc"] = "2026-12-12"
        self.save_manifest()
        with self.assertRaisesRegex(paper.SnapshotError, "cutoff"):
            self.stage()
        with self.assertRaisesRegex(paper.SnapshotError, "YYYY-MM-DD"):
            paper.load_manifest(self.root, "../somewhere")

    def test_render_stages_inputs_and_strips_tokens(self):
        for f in ("base.R", "report.qmd"):
            (self.root / f).write_text("fixture")
        def fake_render(command, *, cwd, env, check):
            self.assertEqual(command, ["quarto", "render", "report.qmd", "--to", "pdf"])
            self.assertNotEqual(cwd, self.root)
            self.assertTrue((cwd / "data" / "clojure.json").is_file())
            self.assertEqual(env["VITALITY_SNAPSHOT_CUTOFF"], "2026-12-11")
            self.assertNotIn("GITHUB_TOKEN", env)
            (cwd / "report.pdf").write_bytes(b"%PDF-fixture")
        with patch.dict(os.environ, {"GITHUB_TOKEN": "fixture.invalid"}), patch.object(subprocess, "run", fake_render):
            result = paper.build(self.root, self.snapshot)
        self.assertEqual(result.read_bytes(), b"%PDF-fixture")
        self.assertFalse((self.root / "data" / "clojure.json").exists())
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["quarto"])):
            with self.assertRaisesRegex(paper.SnapshotError, "not replaced"):
                paper.build(self.root, self.snapshot)
        self.assertEqual(result.read_bytes(), b"%PDF-fixture")


if __name__ == "__main__":
    unittest.main()
