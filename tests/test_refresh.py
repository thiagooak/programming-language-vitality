import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh_snapshot as r


class RefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.begin = r.parse_iso("2026-12-11T00:00:00Z")
        self.end = self.begin + 4 * r.SECOND

    def repo(self, n, timestamp, lang="clojure"):
        return dict(id=n, private=False, fork=False, archived=False, language=r.LANGUAGES[lang],
                    full_name="fixture.invalid/example", description=None, created_at=timestamp,
                    updated_at=timestamp,pushed_at=timestamp,size=1,stargazers_count=0,
                    owner={"id":10,"login":"fixture.invalid","type":"User"})

    def test_split_is_contiguous_resumes_and_deduplicates(self):
        requests=[]
        def search(query):
            requests.append(query)
            if len(requests)==1:
                return {"total_count":101,"incomplete_results":False,"items":[]},False
            if len(requests)==2:
                row=self.repo(1,r.iso(self.begin))
                return {"total_count":2,"incomplete_results":False,"items":[row,row]},False
            return {"total_count":0,"incomplete_results":False,"items":[]},False
        leaves=r.collect_window("clojure",self.begin,self.end,self.root,search)
        self.assertEqual(len(leaves),2)
        self.assertEqual(leaves[0][0]["end_exclusive_utc"],leaves[1][0]["start_utc"])
        self.assertIn("2026-12-11T00:00:00Z..2026-12-11T00:00:01Z",requests[1])
        self.assertEqual([len(x[1]) for x in leaves],[1,0])
        self.assertEqual(r.collect_window("clojure",self.begin,self.end,self.root,
                         lambda _:self.fail("cache must resume without search")),leaves)

    def test_private_and_out_of_window_rows_fail_closed(self):
        outside=self.repo(1,r.iso(self.end))
        for row in (outside,dict(self.repo(1,r.iso(self.begin)),private=True)):
            with self.assertRaises(r.RefreshError):
                r.collect_window("clojure",self.begin,self.end,self.root,
                                 lambda _:({"total_count":1,"incomplete_results":False,"items":[row]},False))
        self.assertEqual(list(self.root.iterdir()),[])

    def test_incomplete_single_second_never_publishes_leaf(self):
        with self.assertRaisesRegex(r.RefreshError,"one-second"):
            r.collect_window("clojure",self.begin,self.begin+r.SECOND,self.root,
                             lambda _:({"total_count":0,"incomplete_results":True,"items":[]},False))
        self.assertEqual(list(self.root.iterdir()),[])

    def test_rate_limit_wait_and_bound(self):
        self.assertEqual(r.retry_delay({"Retry-After":"30"},1),30)
        self.assertEqual(r.retry_delay({"X-RateLimit-Remaining":"0","X-RateLimit-Reset":"125"},1,
                                       now=lambda:100),26)
        with self.assertRaisesRegex(r.RefreshError,"resume"):
            r.retry_delay({"Retry-After":"999"},1)

    def test_seal_only_complete_bundle_and_never_overwrite(self):
        (self.root/"data").mkdir()
        (self.root/"snapshots").mkdir()
        m={"schema_version":1,"snapshot_id":"2026-12-10","cutoff_exclusive_utc":"2026-12-11","archives":{}}
        for i,lang in enumerate(r.LANGUAGES):
            row=r.normalize(self.repo(i+1,"2026-12-10T12:00:00Z",lang),lang)
            payload=r.encoded({"repos":[row]})
            path=self.root/"data"/f"{lang}.json.zip"
            with zipfile.ZipFile(path,"w") as z:
                z.writestr(f"{lang}.json",payload)
            m["archives"][lang]=dict(archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                     json_sha256=hashlib.sha256(payload).hexdigest(),json_bytes=len(payload),rows=1)
        manifest=self.root/"snapshots"/"2026-12-10.json"
        manifest.write_bytes(r.encoded(m))
        original=manifest.read_bytes()
        out=self.root/"output"
        cache=self.root/"cache"
        def broken(q):
            if "language:Elixir" in q:
                raise r.RefreshError("simulated interrupted query")
            return {"total_count":0,"incomplete_results":False,"items":[]},False
        with self.assertRaisesRegex(r.RefreshError,"interrupted"):
            r.refresh(self.root,"2026-12-10","2026-12-11",out,cache,broken,today=dt.date(2026,12,12))
        self.assertFalse((out/"2026-12-11").exists())
        def ok(q):
            if "language:Clojure" in q:
                self.fail("expected Clojure cache to survive")
            return {"total_count":0,"incomplete_results":False,"items":[]},False
        dest=r.refresh(self.root,"2026-12-10","2026-12-11",out,cache,ok,today=dt.date(2026,12,12))
        bundle=(dest/"manifest.json").read_bytes()
        self.assertEqual(json.loads(bundle)["archives"]["zig"]["new_rows"],0)
        checked = r.paper.materialize_snapshot(self.root, str(dest/"manifest.json"), self.root/"verified", r.digest(bundle))
        self.assertEqual(checked["snapshot_id"], "2026-12-11")
        with self.assertRaisesRegex(r.paper.SnapshotError, "Manifest SHA-256"):
            r.paper.materialize_snapshot(self.root, str(dest/"manifest.json"), self.root/"bad-hash", "0"*64)
        second = r.refresh(self.root, str(dest/"manifest.json"), "2026-12-12", out, cache,
                           lambda q:({"total_count":0,"incomplete_results":False,"items":[]},False),
                           today=dt.date(2026,12,13),base_sha256=r.digest(bundle))
        self.assertEqual(json.loads((second/"manifest.json").read_bytes())["base_manifest_sha256"], r.digest(bundle))
        with self.assertRaisesRegex(r.RefreshError,"never overwritten"):
            r.refresh(self.root,"2026-12-10","2026-12-11",out,cache,ok,today=dt.date(2026,12,12))
        self.assertEqual((dest/"manifest.json").read_bytes(),bundle)
        self.assertEqual(manifest.read_bytes(),original)
        invalid = json.loads(bundle)
        invalid["archives"]["zig"]["windows"][0]["start_utc"] = "2026-12-11T00:00:01Z"
        (dest/"manifest.json").write_bytes(r.encoded(invalid))
        with self.assertRaisesRegex(r.paper.SnapshotError, "gap"):
            r.paper.snapshot_source(self.root, str(dest/"manifest.json"))


if __name__=="__main__":
    unittest.main()
