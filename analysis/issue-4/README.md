# Issue #4: What does an apparent departure measure?

**Snapshot:** normalized public GitHub data through December 10, 2026 UTC. The analysis uses individual-owned repositories. It reproduces the paper’s login-based counts and uses stable GitHub owner IDs for the sensitivity tests and audit. This is a retrospective view of repositories that survived into the snapshot, not a historical replay of GitHub’s search index.

## Findings

### 1. Follow-up windows

Simply moving the departure cutoff on the **same** full snapshot cannot change counts for 2020–2023: all four years are completely eligible at 6, 12, and 24 months. That equality is a property of the eligibility rule, not evidence that the proxy is robust. For the informative comparison, mask repositories created on or after each cohort’s observation limit: January 1 following the cohort year, plus 6, 12, or 24 calendar months. First/last observations and singleton status are recomputed from what is visible at each limit.

With all eligible owners, Zig ranks first, Clojure last, and OCaml ahead of Elixir in every year-end comparison for 2020–2023. **Zig’s 2022 rate crosses 1:** 0.939 at 6 months, 1.059 at 12, and 1.178 at 24. Elixir and OCaml exceed 1 in some full-snapshot years but not in any of these matched-follow-up views. The estimates depend on the observation horizon; “above 1” is not an all-purpose health label. Apparent departures can be reclassified as intermediate observations when another repository is created.

| 2023 language | Arrivals | 6-month departures (rate) | 12-month departures (rate) | 24-month departures (rate) |
|---|---:|---:|---:|---:|
| Clojure | 1,507 | 2,389 (0.631) | 2,180 (0.691) | 1,996 (0.755) |
| Elixir | 3,582 | 4,991 (0.718) | 4,563 (0.785) | 4,145 (0.864) |
| OCaml | 2,151 | 2,413 (0.891) | 2,295 (0.937) | 2,193 (0.981) |
| Zig | 2,010 | 1,967 (1.022) | 1,783 (1.127) | 1,611 (1.248) |

### 2. Forks and single-repository owners

- **Forks:** zero of the 284,875 eligible records are flagged as forks, so exclusion changes nothing. The repository search did not opt in to fork results ([GitHub's fork search behavior](https://docs.github.com/en/search-github/searching-on-github/searching-in-forks)). This is not a test of what would happen if forks were included.
- **Singletons:** dropping owner–language pairs with one repository as of the comparison cutoff changes the magnitudes substantially. For the 2023 12-month comparison, Clojure changes from 0.691 to 0.345 and Zig from 1.127 to 1.443. Elixir and OCaml swap order in four of the 12 year/window comparisons; no language changes sides of 1 solely due to this filter in those comparisons. Keep the all-owner result and show the repeat-creator sensitivity, rather than dropping one-repository owners without explanation.
- **Baseline check:** the original login-based computation reproduces all four 2024 arrival and departure counts in the rebuilt report. Stable IDs remove one 2024 Elixir departure and two Zig departures relative to login grouping; the rounded rates and ranking are unchanged.

### 3. Small public-activity audit

Selected 24 apparent 2024 departures by a fixed SHA-256 ordering of owner IDs within language and single-/multiple-repository strata (three per stratum), taking each owner's last observed repository for that language. On December 11, 2026, queried that repository's public default-branch history for a commit attributed by GitHub to the same owner ID, with author and committer dates on or after the 12-month anniversary date and before the snapshot cutoff. Required that the repo still be public, still belonged to that account, and still had the same primary language. See [GitHub's list-commits API](https://docs.github.com/en/rest/commits/commits#list-commits).

**Two of 23 evaluable cases** showed a later owner-authored public commit, one in Clojure and one in Zig. No match was found in the queried repository in 21 evaluable cases. One repository or its commits were not available through the API. The two positive cases show that repository creation can stop while observable public maintenance continues. The sample is stratified and small; this is not a population rate. A non-match says nothing about other repositories, branches, organizations, authorship GitHub cannot link, private work, or other hosts. A commit to a repository also does not establish which language the change used. No account or repository identifiers were saved in the outputs.

## Recommendation for the paper

Use **“last observed public repository creation”** rather than “developer exit.” Report arrivals and apparent departures with the ratio, explicitly distinguish the retrospective full-snapshot estimate from the equal-follow-up comparison, and show sensitivity to one-repository owners. The audit rules out equating the proxy with cessation of public work, but does not invalidate the narrower repository-creation measure.

## Rerun

From the repository root, using the normalized JSONs in `data/`:

```sh
python3 analysis/departure_sensitivity.py --self-test
python3 analysis/departure_sensitivity.py --output-dir /tmp/vitality-issue-4-recheck
# Optional, live and subject to public API visibility and rate limits:
python3 analysis/departure_sensitivity.py --public-audit --output-dir /tmp/vitality-issue-4-live
```

`sensitivity.csv` has numerator, denominator, rate, threshold, end date, and variant for every tested combination. `snapshot.json` records source SHA-256 checksums and the audit seed/date. `public-audit.csv` is aggregate evidence from the live run. The sensitivity results are deterministic on the pinned files; audit results can change with repository visibility and GitHub history. The manuscript and PDF were not changed.
