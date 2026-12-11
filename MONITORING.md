# Weekly vitality monitoring

`monitoring.R` turns the paper’s annual analysis into a repeatable weekly report. It uses the same public, individual-owned GitHub repository population and primary-language classification as `base.R`. The weekly workflow still groups by login and uses a configurable day-based follow-up; the manuscript groups by stable owner ID and uses a calendar year. The dashboard is not an exact reproduction of the paper's estimates. The last observed public repository creation is subject to a one-year follow-up rule, so the replacement-rate series deliberately lags repository creation. It does not measure when a developer stopped using the language.

Run it after refreshing the merged data:

```sh
node fetch-repos.js
node merge-normalize.js
Rscript monitoring.R
```

The default cutoff is one day after the latest repository creation date in the local data. To reproduce a fixed historical snapshot or use a different cadence:

```sh
Rscript monitoring.R --cutoff-date=2026-05-01 --rolling-weeks=12 --history-years=5
```

Outputs are written to `monitoring/`, which is ignored by Git. Keep the action log backed up locally if you add entries:

- `latest_summary.csv` is the scorecard for the latest complete week. `trend_flag` is based on the rolling year-on-year repository signal; `renewal_flag` is the paper metric when enough departure data exists.
- `weekly_metrics.csv` contains weekly repository creation, unique creators, same-ISO-week prior-year comparisons, historical seasonal baselines, and rolling replacement-rate inputs.
- `annual_metrics.csv` preserves the paper’s longer-term context.
- `weekly_repository_creation.png` compares the latest year’s seasonal shape with previous years.
- `weekly_repository_yoy.png` shows the rolling year-on-year signal.
- `rolling_replacement_rate.png` shows the paper metric with the one-year censoring lag visible.
- `annual_replacement_rate.png` provides longer-term context.

## Logging actions

The first run creates `monitoring/actions.csv`. Add one row for each intervention:

```csv
action_date,language,action,channel,notes
2026-06-15,Clojure,Published a beginner onboarding guide,blog,Shared in the monthly community newsletter
```

Use `All` in `language` for an action intended to affect every monitored language. The next run creates `action_effects.csv`, comparing the `rolling-weeks` before and after the action. It reports both raw and seasonally adjusted changes, using matched prior-year weeks where available. The `signal` column is deliberately exploratory: it is a prompt to investigate and replicate, not evidence that the action caused the change. Record major confounders—events, releases, data gaps, or simultaneous campaigns—in `notes`.

For decision-making, prioritize actions that show a positive seasonally adjusted signal across more than one observation window, then repeat them with a pre-registered target and a comparable control language or period where possible. A single unusually strong week should not drive a “do more” decision.

## Suggested extensions

Repository creation is a useful renewal signal but not the whole community. The next measures worth adding are active creators or contributors, issue/PR activity, release cadence, dependency usage, and newcomer retention. Those require event-level or package-registry data rather than the repository snapshot currently collected here. Stars should be treated cautiously: the current dataset contains today’s star total, not the date each star was received, so it cannot support a valid weekly trend without GitHub event data.
