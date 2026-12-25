# World Cup data: what 92 years of results say, and how my 2026 forecast did

[![CI](https://github.com/johnthesooner/world-cup-data/actions/workflows/ci.yml/badge.svg)](https://github.com/johnthesooner/world-cup-data/actions/workflows/ci.yml)
**[Live report](https://johnthesooner.github.io/world-cup-data/)** · [Forecast scorecard](reports/wc2026_scorecard.md) · [SQL](sql/queries.sql) · [Full report](reports/report.md)

SQL and Python analysis of all 964 men's World Cup finals matches from 1930 to 2022, plus a forecast of
the 2026 tournament that I published before it started and then scored.

## What I found

**1. My 2026 forecast was useful for the group stage and weak at picking the winner.** It was
[committed on 2 June 2026](reports/wc2026_forecast.md), nine days before kickoff. Its error on which teams
would leave the groups was 33% lower than a no-skill guess. For the champion it was only 6% lower, and its
top three teams all missed the semi-finals.

![Title chances as published, with the actual semi-finalists highlighted](charts/wc2026_scorecard.png)

**2. A simpler rating had the finalists at the top.** Elo ratings, which this project already computed, had
Argentina first and Spain second. They met in the final, and Spain won. My goal model ranked them ninth and
fifth. The likely reason is that it learned only from World Cup finals, so some teams were rated on three
matches, while Elo uses every international. On the 72 group matches the two methods scored the same.
I made this comparison after the tournament, so it explains the miss and doesn't count as a second forecast.

**3. Hosting is worth a lot, even after allowing for team strength.** Hosts win 61% of matches, against 43%
for the first-listed team on neutral ground. Hosts also won 17.5 points more of the available points than
their Elo ratings predicted (95% interval 10.8 to 24.0, 121 matches).

![Hosts do better than their strength predicts](charts/host_advantage_bootstrap.png)

**4. Scoring fell before 1962 and has been roughly level since.** A line through every tournament suggests a
steady decline. From 1962 onward the slope is close to flat (p = 0.11).

## What I would do differently

- Train the goal model on all internationals, or use Elo as an input.
- Give first-time teams a proper starting rating. Seven had no World Cup history, and the model placed them
  below average partly by accident.
- Use the real knockout bracket. The forecast used an approximation.
- Set the comparison methods before the tournament, so they count as forecasts too.

## How it works

```
pinned CSVs ──> SQLite ──> 14 SQL analyses ──> Markdown, PDF and HTML reports
                  │
                  ├──> Elo ratings from 49,257 internationals
                  ├──> goal model ──> simulated 2026 tournament ──> published forecast ──> scorecard
                  └──> match predictor, tested only on later matches
```

| To review | Look at |
| --- | --- |
| SQL: window functions, CTEs, views | [`sql/queries.sql`](sql/queries.sql), [`sql/schema.sql`](sql/schema.sql) |
| Data checks that stop the build | [`worldcup/validate.py`](worldcup/validate.py) |
| Forecast scoring and intervals | [`worldcup/scorecard.py`](worldcup/scorecard.py) |
| Models | [`worldcup/models.py`](worldcup/models.py) |
| Tests | [`tests/`](tests) |

## Run it

Needs Python 3.12 or later. The first build downloads about 7 MB.

```bash
git clone https://github.com/johnthesooner/world-cup-data.git
cd world-cup-data
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
worldcup build
worldcup report --html --pdf
worldcup score
```

| Command | What it does |
| --- | --- |
| `worldcup build` | Download the data, build the database and check it |
| `worldcup report [--html] [--pdf]` | Run every analysis |
| `worldcup score` | Score the published 2026 forecast |
| `worldcup forecast [--n N]` | Re-run the simulation into a separate file. It won't overwrite the published one |
| `worldcup team NAME [--since YEAR]` | One team's record |
| `worldcup predict TEAM TEAM --neutral` | One match, from the goal model |
| `worldcup validate` | Data checks only |

`make check` runs the linter, type checker and tests.

## The match predictor

A separate logistic model predicts whether the first-listed team wins, from each team's last six World Cup
matches. Every test match is later than the matches the model learned from.

| Method | Brier score (lower is better) |
| --- | --- |
| Match predictor | 0.230 ± 0.007 |
| Always guess the average win rate | 0.248 |

That is about 7% better than guessing: real but small. The [calibration chart](charts/match_predictor_calibration.png)
uses only held-out matches. The model is overconfident at the top: matches it rated at about 70% were won
63% of the time.

## Data and limits

- **Source:** [martj42/international_results](https://github.com/martj42/international_results) (CC0), pinned to
  one commit so the numbers don't move. History runs through 2022. The 2026 results are used only for scoring,
  and all 104 scores matched ESPN's when checked on 25 December 2026.
- **The source doesn't mark the final.** The SQL takes the winner of each tournament's last match, which is right for
  21 of 22 tournaments. In 1950 the title was decided by a group of four. Uruguay beat Brazil the same day
  Sweden beat Spain, and the source lists Sweden's match second. The report shows this mismatch.
- **West Germany counts as Germany and the Soviet Union as Russia**, as in the source.
- **Scores include extra time.** Shootouts are recorded separately.
- **One tournament is a small test.** The champion score rests on a single result.

There are also three [data-art posters](https://johnthesooner.github.io/world-cup-data/#art) made from the same data
(`worldcup art`).

MIT license for the code.
