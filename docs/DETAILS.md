# Details

What the [README](../README.md) leaves out: the pipeline, every command, the match predictor, and the limits of the data.

## Pipeline

```
pinned CSVs ──> SQLite ──> 14 SQL analyses ──> Markdown, PDF and HTML reports
                  │
                  ├──> Elo ratings from 49,257 internationals
                  ├──> goal model ──> simulated 2026 tournament ──> published forecast ──> scorecard
                  └──> match predictor, tested only on later matches
```

## Commands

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

That is about 7% better than guessing: real but small. The [calibration chart](../charts/match_predictor_calibration.png)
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

## What I would do differently

- Train the goal model on all internationals, or use Elo as an input.
- Give first-time teams a proper starting rating. Seven had no World Cup history, and the model placed them
  below average partly by accident.
- Use the real knockout bracket. The forecast used an approximation.
- Set the comparison methods before the tournament, so they count as forecasts too.
