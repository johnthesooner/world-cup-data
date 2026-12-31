# World Cup data: I published a 2026 forecast, then scored it

[![CI](https://github.com/johnthesooner/world-cup-data/actions/workflows/ci.yml/badge.svg)](https://github.com/johnthesooner/world-cup-data/actions/workflows/ci.yml)

**[Website](https://johnthesooner.github.io/world-cup-data/)** · [Forecast scorecard](reports/wc2026_scorecard.md) · [SQL](sql/queries.sql) · [Full report](reports/report.md)

I analyzed all 964 men's World Cup finals matches from 1930 to 2022 with SQL and Python. Then I forecast the 2026
tournament before it started, and scored the forecast afterwards.

## What I found

**My forecast was useful for the group stage and weak at picking the winner.** I
[published it](reports/wc2026_forecast.md) nine days before kickoff. Its error on which teams would get out of the groups
was 33% lower than a no-skill guess. For the champion it was only 6% lower, and my top three teams all missed the semi-finals.

![Title chances as published, with the actual semi-finalists highlighted](charts/wc2026_scorecard.png)

- **A simpler rating did better at the top.** Elo ratings had Argentina first and Spain second, and those two met in the
  final. My model learned only from World Cup matches, while Elo uses every international. I made this comparison after
  the tournament, so it doesn't count as a second forecast.
- **Hosting is worth a lot.** Hosts won 17.5 points more of the available points than their strength predicted (95%
  interval 10.8 to 24.0).
- **Scoring fell before 1962 and has been roughly level since.**

## How it works

1. Python downloads one fixed version of the match data and loads it into SQLite.
2. 14 SQL analyses produce the tables and charts in the report.
3. A goal model simulates the 2026 tournament.
4. A scoring script compares the published forecast with what happened.

| To see | Look at |
| --- | --- |
| SQL: window functions, CTEs, views | [`sql/queries.sql`](sql/queries.sql), [`sql/schema.sql`](sql/schema.sql) |
| Checks that stop the build | [`worldcup/validate.py`](worldcup/validate.py) |
| Forecast model | [`worldcup/models.py`](worldcup/models.py) |
| Forecast scoring | [`worldcup/scorecard.py`](worldcup/scorecard.py) |
| Tests | [`tests/`](tests) |

## Run it

You need Python 3.12 or later. The first build downloads about 7 MB.

```bash
git clone https://github.com/johnthesooner/world-cup-data.git
cd world-cup-data
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
worldcup build
worldcup report --html --pdf
worldcup score
```

## Limits

- One tournament is a small test. The champion score rests on a single result.
- The forecast used an approximate knockout bracket, and some teams were rated on three matches.
- The source doesn't mark which match was the final. I use each tournament's last match, which is right for 21 of 22.

The [details page](docs/DETAILS.md) covers the other commands, a match predictor, the data rules, and what I would do
differently.

Claude, an AI model, helped write much of the code and text. The forecast comes from a statistical goal model, not from AI.

Match data is from [martj42/international_results](https://github.com/martj42/international_results) (CC0). The code is
under the MIT license.
