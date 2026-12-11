# Issue #3: Clojure classification pilot

This audit asks whether GitHub's single primary label misses substantive Clojure-family source. A secondary language is not a GitHub classification error; it is a limitation of using the primary label to define the study sample.

## Samples and manual review

The frozen Clojure-primary cohort supplied two individual-owned repositories from each of 2020–21, 2022–23, 2024–25, and 2026. The enriched secondary cohort came from public JavaScript-, HTML-, and Markdown-primary search results with the clojure or clojurescript topic. Independently selected controls used public repository searches without a Clojure filter: one bounded hour in 2024 for JS and HTML, plus a fallback 2025 Markdown search after the hour produced no eligible records. The searches use bounded sets of returned results and fixed-seed ordering by repository ID. They do not define a representative GitHub sample, and no prevalence estimate is valid.

Repository visibility and primary label were checked at retrieval. Inspection pinned the latest visible default-branch commit at or before December 10, 2026 UTC and its Git tree. No source code was executed. The review credited substantive .clj/.cljs/.cljc code outside vendored, generated, test-only, and documentation-only paths, including runnable educational examples. It did not credit lone formatting fixtures or configuration. We reviewed up to three candidate files per tree and did not treat uninspectable trees as negatives.

| Sample | Primary label | Substantive source | Fixture only | No source found |
|---|---|---:|---:|---:|
| clojure primary | Clojure | 7 | 1 | 0 |
| topic enriched | HTML | 3 | 0 | 1 |
| topic enriched | JavaScript | 3 | 0 | 1 |
| untuned control | HTML | 0 | 0 | 2 |
| untuned control | JavaScript | 0 | 0 | 2 |
| untuned fallback | Markdown | 0 | 0 | 2 |

No eligible individual-owned Markdown-primary repositories were returned by the enriched topic queries. The two Markdown controls came from the separate fallback frame. All 22 pinned trees in this pilot were evaluable. The one fixture-only Clojure-primary repo contained before/after formatting fixtures rather than standalone code.

## Effect on the repository-creation result

Using stable owner IDs, added 6 confirmed secondary-language misses not already in the frozen Clojure sample. The third variant also removes the one confirmed fixture-only primary repository. These are case-only sensitivity checks, not corrections to the full dataset.

| 2024 Clojure sample | First observations | Eligible last observations | Replacement rate |
|---|---:|---:|---:|
| primary only | 1,260 | 1,614 | 0.780669 |
| add confirmed misses | 1,260 | 1,614 | 0.780669 |
| add misses remove fixture | 1,260 | 1,614 | 0.780669 |

Across 2020–2024 the largest absolute Clojure-rate change from these audited corrections was 0.00042 (2023); the 2024 value did not change. Given how few cases were added, this is not evidence that the wider bias is negligible.

Keep primary language as the clearly defined v1 sampling rule. Report that it misses mixed-language projects and may also count fixture-only ones. The enriched cases demonstrate the possibility of bias, not its frequency. To estimate it, define a common source population first, then draw independently from that population with enough coverage of all three non-primary labels.

## Materials

The aggregate year-by-year comparisons are in [sensitivity.csv](sensitivity.csv). This pilot does not alter the primary-language definition or the paper's dataset. Repository and owner identifiers, per-repository evidence, and the local review files are not included.
