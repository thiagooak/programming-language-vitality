# Manuscript readiness

## Reproduce this draft

Run `make paper-check SNAPSHOT=2026-12-10` and `make paper SNAPSHOT=2026-12-10` in a clean checkout. The pinned manifest SHA-256 is `11d70bf2f93330f94ac0f7057eb1e0ecced317d5ab1c3399262ceb9335fb5d1f`. The manuscript cutoff is December 11, 2026 UTC, exclusive. The refreshed and independently versioned data workflow does not change that cutoff.

The build was verified with networking explicitly denied using Python 3.9.6, Quarto 1.9.38, R version 4.6.2 (2026-10-29), and pdfTeX 3.141592653-2.6-1.40.29 (TeX Live 2026). R packages used: tidyverse 2.0.0, jsonlite 2.0.0, writexl 2.0.1, knitr 1.51. These are tested versions, not a dependency lock; PDF bytes may vary by platform or toolchain.

## Results and remaining checks

- On the same snapshot, stable IDs change two 2024 eligible-last counts relative to grouping by login: Elixir 4,456 to 4,455 and Zig 2,953 to 2,951. Reported two-decimal rates and ranking do not change. The manuscript now reports observed owner accounts as context rather than an estimate of community size.
- The [classification pilot](../analysis/issue-3/README.md) demonstrates omissions and fixture-only inclusion. It does not measure prevalence. The [departure audit](../analysis/issue-4/README.md) illustrates continued public work after a last observed creation and sensitivity to equal follow-up and singleton inclusion.
- A previous PDF reported different totals. The older snapshot and procedures have not been matched, so the earlier draft differences cannot be assigned to just deduplication, the new identity key, or any single processing step.
- Before a v1 tag, review the rendered PDF and all tables, confirm the exact artifact and sharing approvals, and record the approved release identifier. A tag, DOI, deposit, and venue submission have not been made.
