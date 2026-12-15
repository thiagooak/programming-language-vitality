# Dataset versions and bundles

The paper and dataset have separate release lifecycles. December 10, 2026 (UTC) remains the paper's pinned snapshot. Refreshing does not update the manuscript cutoff or the historical PDF.

## Create and verify a local version

```sh
make refresh BASE=2026-12-10 THROUGH=YYYY-MM-DD
make paper-check SNAPSHOT=build/snapshots/YYYY-MM-DD/manifest.json
```

A sealed bundle contains `manifest.json` and four matching archives in `data/`. Store or copy them together. Schema v2 pins the base manifest SHA-256, the exact UTC boundaries of successful query windows, the reported/returned/deduplicated counts, and archive and member hashes. The verifier checks that windows are contiguous, that archived new rows match the recorded window counts, and that all four inputs validate without a network connection. A day with zero qualifying results is valid if its window was checked.

The verifier prints the manifest SHA-256. Pass a separately recorded hash to protect a copy received from elsewhere:

```sh
make paper-check SNAPSHOT=/path/to/bundle/manifest.json MANIFEST_SHA256=<sha256>
make refresh BASE=/path/to/bundle/manifest.json BASE_SHA256=<sha256> THROUGH=YYYY-MM-DD
```

An intentionally revised manuscript can render with `make paper SNAPSHOT=/path/to/bundle/manifest.json`. The render fails if the bundle cutoff does not match the manuscript. Archive and manifest hashes are content checks, not proof that GitHub returned a complete census or that content is cleared for sharing.

## Release checklist

- [ ] Keep the source commit, snapshot ID, exclusive cutoff, manifest SHA-256, schema, and build instructions together as the replication record.
- [ ] Document interpretation: repository/owner IDs identify GitHub records and accounts, language and owner metadata are snapshot-time observations, and the search data are not a census. The archives contain normalized JSON, with separate language files and repository counts in the manifest.
- [ ] Review reuse terms and privacy before any deposit. Preserve raw working caches and row-level audit evidence locally. Publish only approved files via an approved route; public visibility alone does not grant permission to redistribute metadata. See [GitHub research-use restrictions](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies#7-information-usage-restrictions).
- [ ] If publishing an aggregate rather than the input snapshots, label it as aggregate evidence, document the missing reproduction step, and do not claim that it can rebuild the paper by itself.
- [ ] Archive an immutable approved release and cite its exact [version DOI](https://support.zenodo.org/help/en-gb/1-upload-deposit/97-what-is-doi-versioning). Record the identifier in the manuscript after deposit. Never change the files associated with an older citation.
