-- Analysis queries for the FIFA World Cup finals.
--
-- All queries read from the `world_cup_matches` view (defined in schema.sql),
-- which already restricts to the finals tournament -- so no query repeats the
-- tournament filter, and the team-name caveat documented on that view applies
-- here too (Germany/Russia totals span their historical predecessors).
--
-- Each query is introduced by a "-- name:" header. analyze.py splits the file
-- on those headers, runs each block, and prints the full result. The optional
-- "-- chart:" header tells analyze.py to plot that result. Row limits, when
-- wanted, live in the SQL itself via LIMIT.

-- name: Tournaments, matches and goals by year
-- A pulse of every finals: how many matches were played and how freely goals came.
-- chart: line | x=year | y=goals_per_match | title=Goals per match, World Cup finals
SELECT
    CAST(strftime('%Y', match_date) AS INTEGER) AS year,
    COUNT(*)                                    AS matches,
    SUM(home_score + away_score)                AS goals,
    ROUND(AVG(home_score + away_score), 2)      AS goals_per_match
FROM world_cup_matches
GROUP BY year
ORDER BY year;

-- name: Most finals matches played, by nation
-- Counts every appearance whether the team was listed home or away.
SELECT team, COUNT(*) AS matches_played
FROM (
    SELECT home_team AS team FROM world_cup_matches
    UNION ALL
    SELECT away_team AS team FROM world_cup_matches
)
GROUP BY team
ORDER BY matches_played DESC
LIMIT 15;

-- name: Win / draw / loss record by nation
-- Wins, draws and losses across all finals matches, ranked by wins.
WITH appearances AS (
    SELECT home_team AS team, home_score AS gf, away_score AS ga FROM world_cup_matches
    UNION ALL
    SELECT away_team AS team, away_score AS gf, home_score AS ga FROM world_cup_matches
)
SELECT
    team,
    COUNT(*)                                 AS played,
    SUM(CASE WHEN gf > ga THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN gf = ga THEN 1 ELSE 0 END) AS draws,
    SUM(CASE WHEN gf < ga THEN 1 ELSE 0 END) AS losses,
    SUM(gf)                                  AS goals_for,
    SUM(ga)                                  AS goals_against
FROM appearances
GROUP BY team
HAVING played >= 10
ORDER BY wins DESC
LIMIT 15;

-- name: Top goal scorers in World Cup history
-- Joins individual goals to finals matches; own goals are excluded.
-- chart: bar | x=scorer | y=goals | title=Top World Cup goal scorers
SELECT
    g.scorer,
    g.team,
    COUNT(*)                                       AS goals,
    SUM(CASE WHEN g.penalty = 1 THEN 1 ELSE 0 END) AS penalties
FROM goals g
JOIN world_cup_matches m
    ON  m.match_date = g.match_date
    AND m.home_team  = g.home_team
    AND m.away_team  = g.away_team
WHERE g.own_goal = 0
    AND g.scorer IS NOT NULL
GROUP BY g.scorer, g.team
ORDER BY goals DESC
LIMIT 15;

-- name: Biggest winning margins in a finals match
SELECT
    match_date,
    home_team,
    away_team,
    home_score,
    away_score,
    ABS(home_score - away_score) AS margin
FROM world_cup_matches
ORDER BY margin DESC, (home_score + away_score) DESC
LIMIT 15;

-- name: Penalty shootout records by nation
-- A shootout means a knockout tie level after extra time. Counts shootouts
-- contested versus won for finals matches only.
WITH wc_shootouts AS (
    SELECT s.*
    FROM shootouts s
    JOIN world_cup_matches m
        ON  m.match_date = s.match_date
        AND m.home_team  = s.home_team
        AND m.away_team  = s.away_team
),
contested AS (
    SELECT home_team AS team, winner FROM wc_shootouts
    UNION ALL
    SELECT away_team AS team, winner FROM wc_shootouts
)
SELECT
    team,
    COUNT(*)                                       AS shootouts,
    SUM(CASE WHEN team = winner THEN 1 ELSE 0 END) AS won,
    SUM(CASE WHEN team = winner THEN 0 ELSE 1 END) AS lost
FROM contested
GROUP BY team
ORDER BY shootouts DESC, won DESC
LIMIT 15;

-- name: World Cup titles by nation (derived from match data)
-- Champions derived by the world_cup_champions view (final winner, shootouts
-- resolved). See the next query for the one edition this heuristic misreads.
-- chart: bar | x=champion | y=titles | title=World Cup titles by nation (derived)
SELECT champion, COUNT(*) AS titles
FROM world_cup_champions
GROUP BY champion
ORDER BY titles DESC, champion;

-- name: Derived champion vs the record (heuristic check)
-- The "last match of the tournament = the final" rule recovers the champion for
-- every edition except 1950, whose title was decided by a final round-robin
-- group rather than a single final. Only mismatches are listed, so an empty
-- result would mean the heuristic agreed with the record everywhere.
SELECT c.year,
       c.champion AS derived,
       k.champion AS actual
FROM world_cup_champions c
JOIN known_champions k ON k.year = c.year
WHERE c.champion <> k.champion
ORDER BY c.year;

-- name: World Cup titles by confederation
-- chart: bar | x=confederation | y=titles | title=World Cup titles by confederation
SELECT d.confederation, COUNT(*) AS titles
FROM world_cup_champions c
JOIN dim_team d ON d.team = c.champion
GROUP BY d.confederation
ORDER BY titles DESC;

-- name: Host-nation advantage (home soil vs neutral ground)
-- For non-neutral finals matches the listed home_team is the host nation. On
-- neutral ground "home" is only the dataset's listing order, and the team listed
-- first tends to be the stronger one (it wins 43% and loses 34%). This table is
-- therefore a raw comparison. The next query adjusts for team strength.
-- Percentages are from the home_team's perspective.
SELECT
    CASE WHEN neutral = 0 THEN 'host nation (home soil)' ELSE 'neutral venue' END AS venue,
    COUNT(*) AS matches,
    ROUND(100.0 * SUM(CASE WHEN home_score > away_score THEN 1 ELSE 0 END) / COUNT(*), 1) AS win_pct,
    ROUND(100.0 * SUM(CASE WHEN home_score = away_score THEN 1 ELSE 0 END) / COUNT(*), 1) AS draw_pct,
    ROUND(100.0 * SUM(CASE WHEN home_score < away_score THEN 1 ELSE 0 END) / COUNT(*), 1) AS loss_pct
FROM world_cup_matches
GROUP BY venue
ORDER BY venue;

-- name: Host-nation advantage at similar team strength
-- Splits matches by the ELO gap going in, so hosts are compared with first-listed
-- teams that were about as strong relative to their opponent. A positive gap means
-- the first-listed team was rated higher. points_pct counts a draw as half a win.
WITH rated AS (
    SELECT m.neutral,
           e.home_elo_pre - e.away_elo_pre AS elo_gap,
           CASE WHEN m.home_score > m.away_score THEN 1.0
                WHEN m.home_score = m.away_score THEN 0.5
                ELSE 0.0 END AS points
    FROM world_cup_matches m
    JOIN elo_history e ON e.match_date = m.match_date
                      AND e.home_team  = m.home_team
                      AND e.away_team  = m.away_team
),
banded AS (
    SELECT *,
           CASE WHEN elo_gap < -100 THEN 1 WHEN elo_gap <= 100 THEN 2 ELSE 3 END AS band
    FROM rated
)
SELECT CASE band WHEN 1 THEN 'weaker by 100+'
                 WHEN 2 THEN 'within 100'
                 ELSE 'stronger by 100+' END AS first_listed_team,
       SUM(neutral = 0) AS host_matches,
       ROUND(100.0 * AVG(CASE WHEN neutral = 0 THEN points END), 1) AS host_points_pct,
       SUM(neutral = 1) AS neutral_matches,
       ROUND(100.0 * AVG(CASE WHEN neutral = 1 THEN points END), 1) AS neutral_points_pct
FROM banded
GROUP BY band
ORDER BY band;

-- name: Peak ELO rating by nation (top 20)
-- ELO ratings are computed from all international matches chronologically, then
-- recorded for World Cup finals matches. Peak ELO captures each nation's
-- all-time high, which roughly aligns with their dominant era.
-- chart: bar | x=team | y=peak_elo | title=Peak ELO rating by nation (top 20)
SELECT team,
       ROUND(MAX(home_elo_post), 0) AS peak_elo
FROM (
    SELECT home_team AS team, home_elo_post FROM elo_history
    UNION ALL
    SELECT away_team, away_elo_post FROM elo_history
)
GROUP BY team
ORDER BY peak_elo DESC
LIMIT 20;

-- name: Most ELO upsets in World Cup history (top 15)
-- An "upset" is defined as the pre-match favourite losing: home expected > 0.60
-- but lost, or home expected < 0.40 but won. Higher ELO gap = bigger surprise.
SELECT match_date,
       home_team,
       away_team,
       home_score,
       away_score,
       ROUND(home_elo_pre, 0) AS home_elo,
       ROUND(away_elo_pre, 0) AS away_elo,
       ROUND(ABS(home_elo_pre - away_elo_pre), 0) AS elo_gap,
       ROUND(exp_home, 3) AS expected_home_win
FROM elo_history
WHERE is_upset = 1
ORDER BY elo_gap DESC
LIMIT 15;

-- name: When are World Cup goals scored? (by 15-minute band)
-- Uses the goal-level data; goals without a recorded minute are excluded.
-- chart: bar | x=band | y=goals | title=World Cup goals by 15-minute band
SELECT
    CASE
        WHEN g.minute <= 15 THEN '01-15'
        WHEN g.minute <= 30 THEN '16-30'
        WHEN g.minute <= 45 THEN '31-45'
        WHEN g.minute <= 60 THEN '46-60'
        WHEN g.minute <= 75 THEN '61-75'
        WHEN g.minute <= 90 THEN '76-90'
        ELSE '90+'
    END AS band,
    COUNT(*) AS goals
FROM goals g
JOIN world_cup_matches m
    ON  m.match_date = g.match_date
    AND m.home_team  = g.home_team
    AND m.away_team  = g.away_team
WHERE g.minute IS NOT NULL
GROUP BY band
ORDER BY band;
