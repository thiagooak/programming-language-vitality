# Programming Language Vitality

The checked-in [historical draft](report.pdf) is not replaced by a build. Use the command below for the current manuscript.

## Rebuild the paper from a pinned snapshot

Prerequisites: Make, Python 3.9+, Quarto, R with `tidyverse`, `jsonlite`, `writexl`, and `knitr`, plus a local TeX installation with `pdflatex` and the manuscript's LaTeX packages (including `draftwatermark`). Install these separately before working offline.

```sh
make paper SNAPSHOT=2026-12-10
# Output: build/paper/2026-12-10/report.pdf
```

The snapshot ID is the last included UTC day. The build checks both the four archive SHA-256s and the hashes of their normalized JSON against [the manifest](snapshots/2026-12-10.json). It checks the repository counts, unpacks into temporary storage, and renders with the manifest cutoff. If any verification or the render fails, it leaves a prior PDF output alone. The build does not read pre-existing `data/*.json`, fetch from GitHub, or modify the tracked draft. It strips GitHub token environment variables and disables Quarto's automatic LaTeX package installation. Different installed toolchain versions may produce different PDF bytes.

If Quarto isn't on your path, run `make paper QUARTO=/path/to/quarto` and put your TeX binaries on `PATH`.

```sh
make paper-check SNAPSHOT=2026-12-10  # Verify the inputs without R or Quarto
make test-paper                       # Run the small offline test fixtures
```

## Create a newer snapshot (separate from the paper build)

```sh
make refresh BASE=2026-12-10 THROUGH=YYYY-MM-DD
make test-refresh
```

Choose a fully elapsed UTC day after the base snapshot. Refresh uses a GitHub token from `GITHUB_TOKEN` / `GH_TOKEN` or your existing `gh` sign-in. It verifies the committed base, then checks only newer creation dates; historical values are not re-fetched. It splits capped or incomplete searches into non-overlapping windows, records the returned inventory and GitHub's approximate counts, and resumes from `build/refresh-cache/` after an interruption. Counts represent GitHub search results, not a census. If cached search evidence itself is suspect, move that cache aside and rerun.

When every language has coverage, the command seals a new local bundle at `build/snapshots/<date>/`. It never overwrites an existing bundle, the committed archives, the paper cutoff, or the existing PDF. Even a window with zero results is recorded. A later refresh can start from a verified local bundle. See [dataset versions and bundles](docs/dataset-release.md). The current paper continues to use its pinned snapshot.

The original `node fetch-repos.js` and `node merge-normalize.js` commands are retained for older local workflows.
