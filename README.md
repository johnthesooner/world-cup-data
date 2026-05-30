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
- **Tested** — offline pytest suite over an in-memory SQLite fixture, plus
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

worldcup            # build the database if needed, then write/print the report
worldcup --rebuild  # re-download the dataset and rebuild
worldcup team Brazil --since 1990
worldcup validate   # run data-quality checks against an existing database
```

Outputs that land on disk:

| Path | Contents |
| --- | --- |
| `worldcup.db` | SQLite database (rebuildable; gitignored) |
| `data/*.csv` | cached source CSVs (gitignored) |
| `charts/*.png` | one chart per query that declares `-- chart:` |
| `reports/report.md` | the report — tables + embedded charts, viewable on GitHub |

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
  build_db.py      load CSVs + dimension tables, run validation
  validate.py      data-quality invariants; runnable read-only standalone
  analyze.py       parse queries.sql, execute, render charts
  report.py        write reports/report.md
  cli.py           `worldcup` console command (subcommands + --rebuild)
  reference.py     curated dim_team (confederation map) + KNOWN_CHAMPIONS

sql/
  schema.sql       tables, indexes, world_cup_matches / _finals / _champions views
  queries.sql      analysis blocks (`-- name:` headers, optional `-- chart:`)

tests/             offline pytest suite over an in-memory SQLite fixture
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
| `worldcup report` | Run every analysis, write `reports/report.md` + charts |
| `worldcup validate` | Run data-quality checks against an existing DB (read-only) |
| `worldcup team NAME [--since Y] [--include-qualifiers]` | Per-team report |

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

## Design decisions worth knowing about

| Decision | Why |
| --- | --- |
| **Dataset pinned to a commit SHA** | `master` moves; pinning makes the build reproducible. Override via env. |
| **`world_cup_matches` view as the single filter source** | The `tournament = 'FIFA World Cup'` predicate lives in exactly one place. |
| **Validation raises, not asserts** | `python -O` strips `assert`, silently disabling the safety net. |
| **Analysis DB opened read-only** | The analysis step has no business mutating the database — and SQLite enforces it. |
| **Dimension tables loaded from `reference.py`** | Curated, version-controlled, and validated for coverage (every finals team must have a confederation). |
| **Champions derived in SQL, cross-checked vs `known_champions`** | The 1950 mismatch is a *result*, not an embarrassment to hide. |
| **`logging` for diagnostics, `print` for the report tables** | Diagnostics should be routable; the report itself is the product. |

## Testing & CI

```bash
ruff check . && mypy worldcup && pytest -q
```

`.github/workflows/ci.yml` runs the same three checks on Python 3.11 and 3.12
for every push and pull request. Tests are fully offline (no dataset
download), backed by an in-memory SQLite fixture built from `sql/schema.sql`.

## Adding an analysis

1. Append a `-- name: <title>` block to `sql/queries.sql`. Optionally add a
   `-- chart: <line|bar> | x=<col> | y=<col> | title=<text>` directive.
2. Re-run `worldcup report` — the new section and any chart appear in
   `reports/report.md` automatically. No Python change needed.
