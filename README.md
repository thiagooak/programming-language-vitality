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

## Collect development data (separate from the paper build)

```sh
npm install
node fetch-repos.js --coverage
node fetch-repos.js
node merge-normalize.js
```

These commands update local working data; they do not replace the paper's pinned snapshot. The repeatable refresh and publication workflow for future snapshots is separate work under #5.
