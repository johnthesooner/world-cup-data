-- World Cup analytics schema (SQLite).
-- Source: martj42/international_results (date, teams, scores, tournament, venue).
-- Three tables mirror the three source CSVs; analysis queries join them on
-- (match_date, home_team, away_team), the natural key that links a match to its
-- goals and any penalty shootout.

-- Drop views before tables (views depend on them), then rebuild bottom-up.
DROP VIEW IF EXISTS world_cup_champions;
DROP VIEW IF EXISTS world_cup_finals;
DROP VIEW IF EXISTS wc_goals;
DROP VIEW IF EXISTS world_cup_matches;
DROP TABLE IF EXISTS elo_history;
DROP TABLE IF EXISTS matches;
DROP TABLE IF EXISTS goals;
DROP TABLE IF EXISTS shootouts;
DROP TABLE IF EXISTS dim_team;
DROP TABLE IF EXISTS known_champions;

CREATE TABLE matches (
    match_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    match_date TEXT    NOT NULL,          -- ISO yyyy-mm-dd
    home_team  TEXT    NOT NULL,
    away_team  TEXT    NOT NULL,
    home_score INTEGER NOT NULL,
    away_score INTEGER NOT NULL,
    tournament TEXT    NOT NULL,
    city       TEXT,
    country    TEXT,                       -- host country of the fixture
    neutral    INTEGER NOT NULL            -- 1 if played on neutral ground
);

CREATE TABLE goals (
    goal_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    match_date TEXT    NOT NULL,
    home_team  TEXT    NOT NULL,
    away_team  TEXT    NOT NULL,
    team       TEXT    NOT NULL,           -- team credited with the goal
    scorer     TEXT,
    minute     INTEGER,
    own_goal   INTEGER NOT NULL,
    penalty    INTEGER NOT NULL
);

CREATE TABLE shootouts (
    match_date    TEXT NOT NULL,
    home_team     TEXT NOT NULL,
    away_team     TEXT NOT NULL,
    winner        TEXT NOT NULL,
    first_shooter TEXT
);

-- Dimension tables, populated from worldcup/reference.py (data the source CSVs
-- do not carry): each finals team's confederation, and the canonical champions.
CREATE TABLE dim_team (
    team          TEXT PRIMARY KEY,
    confederation TEXT NOT NULL
);

CREATE TABLE known_champions (
    year     INTEGER PRIMARY KEY,
    champion TEXT NOT NULL
);

-- ELO rating history for every World Cup finals match, populated during build.
-- home_elo_pre / away_elo_pre are the ratings going INTO the match (computed
-- from all international matches up to that point, not just WC matches).
CREATE TABLE elo_history (
    match_date    TEXT    NOT NULL,
    home_team     TEXT    NOT NULL,
    away_team     TEXT    NOT NULL,
    home_score    INTEGER NOT NULL,
    away_score    INTEGER NOT NULL,
    home_elo_pre  REAL    NOT NULL,
    away_elo_pre  REAL    NOT NULL,
    home_elo_post REAL    NOT NULL,
    away_elo_post REAL    NOT NULL,
    exp_home      REAL    NOT NULL,   -- pre-match expected score for home (0-1)
    is_upset      INTEGER NOT NULL    -- 1 if the clear favourite lost
);

CREATE INDEX idx_matches_tournament ON matches (tournament);
CREATE INDEX idx_matches_key        ON matches (match_date, home_team, away_team);
CREATE INDEX idx_goals_key          ON goals (match_date, home_team, away_team);
CREATE INDEX idx_shootouts_key      ON shootouts (match_date, home_team, away_team);

-- The finals tournament only (no qualifiers). Every analysis query reads from
-- this view so the tournament filter lives in exactly one place.
--
-- Team-name caveat: the source records each match under the name in use at the
-- time, with two FIFA-successor merges already applied -- "West Germany" appears
-- as "Germany" and the "Soviet Union" as "Russia" -- while "Yugoslavia" and
-- "Czechoslovakia" stay distinct from "Serbia" and "Czech Republic". So a row
-- for Germany or Russia spans both the historical and modern nation; the others
-- do not. We surface the data as-is rather than impose a contestable re-merge.
CREATE VIEW world_cup_matches AS
SELECT * FROM matches WHERE tournament = 'FIFA World Cup';

-- The blessed goals-of-the-finals join. Goals link to matches only by the
-- natural key (match_date, home_team, away_team), and that key is NOT unique in
-- the friendlies-inclusive `matches` table -- so a naive `goals JOIN matches`
-- fans every goal row out severalfold and silently inflates any COUNT. Joining
-- through world_cup_matches (one row per finals fixture) keeps it 1:1. Always
-- read World Cup goals from here rather than re-deriving the join.
CREATE VIEW wc_goals AS
SELECT g.goal_id,
       g.match_date,
       CAST(strftime('%Y', g.match_date) AS INTEGER) AS year,
       m.home_team,
       m.away_team,
       m.home_score,
       m.away_score,
       m.city,
       m.country,
       g.team,
       g.scorer,
       g.minute,
       g.own_goal,
       g.penalty,
       d.confederation
FROM goals g
JOIN world_cup_matches m
  ON  g.match_date = m.match_date
  AND g.home_team  = m.home_team
  AND g.away_team  = m.away_team
LEFT JOIN dim_team d ON g.team = d.team;

-- The "final" of each tournament, derived heuristically as the last match of
-- that year's finals (latest date, breaking ties by match_id). This holds for
-- every edition with a single-match final. The known exception is 1950, whose
-- title was decided by a final round-robin group rather than one final -- the
-- world_cup_champions cross-check against known_champions surfaces exactly that.
CREATE VIEW world_cup_finals AS
WITH ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY strftime('%Y', match_date)
               ORDER BY match_date DESC, match_id DESC
           ) AS rn
    FROM world_cup_matches
)
SELECT CAST(strftime('%Y', match_date) AS INTEGER) AS year,
       match_date, home_team, away_team, home_score, away_score
FROM ranked
WHERE rn = 1;

-- The derived champion per year: the final's winner, resolving a draw via the
-- penalty shootout result. Join known_champions to compare with the record.
CREATE VIEW world_cup_champions AS
SELECT f.year,
       f.home_team,
       f.away_team,
       f.home_score,
       f.away_score,
       CASE
           WHEN f.home_score > f.away_score THEN f.home_team
           WHEN f.away_score > f.home_score THEN f.away_team
           ELSE s.winner
       END AS champion
FROM world_cup_finals f
LEFT JOIN shootouts s
    ON  s.match_date = f.match_date
    AND s.home_team  = f.home_team
    AND s.away_team  = f.away_team;
