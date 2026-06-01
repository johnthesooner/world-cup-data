# world-cup-data

A reproducible ETL pipeline + SQL analytics layer over **FIFA World Cup**
finals: Python loads a pinned commit of a public match dataset into SQLite,
then a curated set of SQL analyses produces a Markdown report with a chart
gallery — no manual download, no cloud accounts, no notebooks required to read
the results.

> ![CI](https://github.com/OWNER/world-cup-data/actions/workflows/ci.yml/badge.svg)
> *(Badge activates once the repo is pushed; replace `OWNER` with the GitHub
> account.)*

## What you'll find

- **Reproducible** — the dataset is pinned to an exact commit SHA, atomic
  downloads can't leave a half-fetched cache, and the build is deterministic.
- **Validated** — `validate()` enforces invariants (match count floor, no null
  scores, unique join keys, full confederation coverage, non-empty joins) and
  raises `DataValidationError` so `python -O` can't disable the safety net.
- **Predictive** — an ELO rating system, a Poisson/Dixon-Coles model, Monte
  Carlo tournament simulation, and a logistic match predictor trained with
  temporal cross-validation (no look-ahead leakage).
- **Three output formats** — Markdown (viewable on GitHub), a multi-page PDF,
  and a self-contained interactive Plotly HTML report.
- **Tested** — 35-test offline pytest suite over in-memory SQLite fixtures, plus
  ruff + mypy on every push via GitHub Actions.
- **Honest about the data** — the analysis explicitly surfaces what the source
  *can't* answer, including the [1950 caveat](#known-limitation--1950) the
  champions heuristic exposes.

## Quickstart

```bash
git clone <repo>
cd world-cup-data
python3 -m venv --system-site-packages .venv && source .venv/bin/activate
pip install -e ".[dev]"

worldcup                          # build the database if needed, then report
worldcup --rebuild                # re-download the dataset and rebuild
worldcup report --pdf --html      # also write PDF + interactive HTML
worldcup team Brazil --since 1990 # per-team history
worldcup predict Brazil Germany --neutral  # Poisson-DC match prediction
worldcup simulate --n 10000       # Monte Carlo 2026 championship probabilities
worldcup validate                 # data-quality checks (read-only)
```

Outputs that land on disk:

| Path | Contents |
| --- | --- |
| `worldcup.db` | SQLite database (rebuildable; gitignored) |
| `data/*.csv` | cached source CSVs (gitignored) |
| `charts/*.png` | 10 charts: SQL-query charts + M3 analytical charts |
| `reports/report.md` | Markdown report — tables + embedded charts, viewable on GitHub |
| `reports/WorldCup_Analytics.pdf` | PDF version with cover page (`--pdf`) |
| `reports/report.html` | Self-contained interactive Plotly report (`--html`) |

## A taste of the output

The full report is at [`reports/report.md`](reports/report.md). Two highlights:

**Goals per match across every World Cup**
![goals per match](charts/tournaments_matches_and_goals_by_year.png)

**Derived champion vs the record** — the heuristic ("the final is the last
match of the tournament; resolve draws via the shootout") recovers the
champion for 21 of 22 editions. The one disagreement is the analytical
centrepiece:

| year | derived | actual |
| --- | --- | --- |
| 1950 | Sweden | Uruguay |

See [the 1950 caveat](#known-limitation--1950) below.

## Project layout

```
worldcup/        package
  config.py        paths, dataset SHA pin, network/threshold tuning, logging
  fetch_data.py    atomic download with retry + backoff
  build_db.py      load CSVs + dimension tables, run validation + ELO computation
  validate.py      data-quality invariants; runnable read-only standalone
  analyze.py       parse queries.sql, execute, render charts; M3 analytical charts
  models.py        ELO ratings, Poisson-DC model, Monte Carlo simulation,
                   logistic match predictor (temporal CV, Brier score)
  report.py        write report.md / PDF / interactive HTML
  cli.py           `worldcup` console command (all subcommands)
  reference.py     curated dim_team (confederation map) + KNOWN_CHAMPIONS

sql/
  schema.sql       tables + elo_history, world_cup_matches / _finals / _champions
  queries.sql      13 analysis blocks (`-- name:` headers, optional `-- chart:`)

tests/             35-test offline pytest suite over in-memory SQLite fixtures
notebooks/         exploratory Jupyter notebook
.github/workflows/ ruff + mypy + pytest CI
pyproject.toml     deps, dev extras, ruff/mypy/pytest config, console_scripts
```

## CLI reference

| Command | What it does |
| --- | --- |
| `worldcup` *(default)* | Build the DB if missing, then `report` |
| `worldcup --rebuild` | Force re-download + rebuild, then report |
| `worldcup build` | Just build + validate the database |
| `worldcup report [--pdf] [--html]` | Run every analysis; write MD + optional PDF/HTML |
| `worldcup validate` | Data-quality checks against an existing DB (read-only) |
| `worldcup team NAME [--since Y] [--include-qualifiers]` | Per-team report |
| `worldcup predict HOME AWAY [--neutral]` | Match prediction via Poisson-DC model |
| `worldcup simulate [--n N] [--top N]` | Monte Carlo 2026 championship probabilities |

## Data source

[**martj42/international_results**](https://github.com/martj42/international_results)
— a community-maintained CSV record of every international football match
since 1872, with companion `goalscorers.csv` and `shootouts.csv`. The build
filters to `tournament = 'FIFA World Cup'` (964 finals matches across 22
editions through 2022). Pinned to commit `d903138` — override with
`WORLDCUP_DATASET_REF=<sha|branch|tag>` to bump deliberately.

### Data caveats the analyses honour

- **Team names** follow the source's FIFA-successor convention: *West Germany*
  is folded into *Germany*, and the *Soviet Union* into *Russia*. *Yugoslavia*
  and *Czechoslovakia* are kept distinct from *Serbia* and the *Czech
  Republic*. Germany's and Russia's totals therefore span their predecessors.
- **Confederations** in `dim_team` use each nation's *current* membership
  (e.g. Australia under AFC, Israel under UEFA), not its membership at the
  time those matches were played.
- **Goal records** start in 1916, so individual-scorer queries on very early
  World Cups will look sparse compared with the match-level aggregates.

### Known limitation — 1950

The source dataset never tags which match was the final. The
`world_cup_champions` view derives the champion as the winner of each
tournament's last match (resolving drawn finals via `shootouts`). This is
correct for every edition with a single-match final — i.e. 21 of 22.

**1950 used a final round-robin group** rather than a one-off final. The
heuristic picks Sweden's third-place-decider as the "last match" and so reads
Sweden as champion; Uruguay actually won the title in the decisive Maracanazo
match earlier the same day. The `Derived champion vs the record` query
intentionally surfaces this single disagreement rather than silently papering
over it.

## What this required figuring out

Two problems that look simple and aren't:

**The 1950 champion problem.** The source dataset records match results but
never marks which match was the final. The obvious heuristic — "the last match
of the year is the final" — works for 21 of 22 World Cups. 1950 is the
exception: FIFA used a final round-robin group, and the decisive match (Uruguay
vs Brazil) happened to be scheduled before the last day's dead-rubber. Instead
of hiding the failure, the `world_cup_champions` view deliberately produces the
wrong answer for 1950, and the `Derived champion vs the record` query surfaces
it as a named discrepancy. The mismatch is the result, not an embarrassment.

**Temporal cross-validation.** The logistic match predictor uses rolling 6-match
form features (win rate, goals scored/conceded) computed *strictly before* each
match — no target leakage. Evaluation uses `TimeSeriesSplit(n_splits=5)`, so
every fold trains on past data and tests on future matches. Standard k-fold
would let future outcomes bleed into training features, inflating accuracy. The
reported Brier score is therefore a pessimistic-but-honest estimate of
out-of-sample calibration.

## Design decisions worth knowing about

| Decision | Why |
| --- | --- |
| **Dataset pinned to a commit SHA** | `master` moves; pinning makes the build reproducible. Override via env. |
| **`world_cup_matches` view as the single filter source** | The `tournament = 'FIFA World Cup'` predicate lives in exactly one place. |
| **Validation raises, not asserts** | `python -O` strips `assert`, silently disabling the safety net. |
| **Analysis DB opened read-only** | The analysis step has no business mutating the database — and SQLite enforces it. |
| **Dimension tables loaded from `reference.py`** | Curated, version-controlled, and validated for coverage (every finals team must have a confederation). |
| **Champions derived in SQL, cross-checked vs `known_champions`** | The 1950 mismatch is a *result*, not an embarrassment to hide. |
| **ELO computed over all 49k matches, not just WC** | WC-only ELO resets context between editions; using all internationals gives ratings that reflect genuine current form going *into* each tournament. |
| **Poisson-DC τ-correction on low scores** | Goals are discrete; a pure Poisson model over-predicts 0-0 draws and under-predicts 1-0/0-1 results. The Dixon-Coles τ term adjusts the four low-score joint probabilities while the rest of the matrix remains standard Poisson. |
| **Σ attack = 0 identifiability constraint** | Without it the attack/defence pairs are only identified up to a constant, making parameter values (and comparisons across teams) meaningless. |
| **Temporal CV, not k-fold, for the match predictor** | k-fold lets future match outcomes leak into training features via the rolling form window. TimeSeriesSplit guarantees every test fold is strictly later than its training fold. |
| **Treemap squarify from scratch** | Avoids the `squarify` package dependency; the row-based algorithm is ~40 lines and sufficient for a portfolio chart. |
| **`logging` for diagnostics, `print` for the report tables** | Diagnostics should be routable; the report itself is the product. |

## Testing & CI

```bash
ruff check . && mypy worldcup && pytest -q
```

`.github/workflows/ci.yml` runs the same three checks on Python 3.11 and 3.12
for every push and pull request. **35 tests** are fully offline (no dataset
download), backed by in-memory SQLite fixtures built from `sql/schema.sql`.
Model tests verify: ELO is zero-sum, Σ attack=0 holds post-fit, Poisson
probabilities sum to 1, MC simulation probabilities sum to 1, and fixed seeds
produce reproducible results.

## Adding an analysis

1. Append a `-- name: <title>` block to `sql/queries.sql`. Optionally add a
   `-- chart: <line|bar> | x=<col> | y=<col> | title=<text>` directive.
2. Re-run `worldcup report` — the new section and any chart appear in
   `reports/report.md` automatically. No Python change needed.
