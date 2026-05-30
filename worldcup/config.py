"""Central configuration and shared paths for the World Cup pipeline.

Everything that another module might otherwise hardcode lives here: the dataset
source (pinned to an exact commit for reproducibility), filesystem locations,
network tuning, and the data-quality thresholds. Selected values can be
overridden from the environment so a run can be retargeted without code edits.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

# --- Dataset source -------------------------------------------------------
# Pin to an immutable commit, not a moving branch, so results are reproducible.
# Override with WORLDCUP_DATASET_REF=<sha|branch|tag> to deliberately bump it.
DATASET_REPO = "martj42/international_results"
DATASET_REF = os.environ.get(
    "WORLDCUP_DATASET_REF", "d903138662b44ba5a31fcfd86ffc111ba8c313fa"
)
BASE_URL = f"https://raw.githubusercontent.com/{DATASET_REPO}/{DATASET_REF}"
FILES = ("results.csv", "goalscorers.csv", "shootouts.csv")

# --- Filesystem layout ----------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SQL_DIR = ROOT / "sql"
CHART_DIR = ROOT / "charts"
REPORTS_DIR = ROOT / "reports"
REPORT_PATH = REPORTS_DIR / "report.md"
SCHEMA_PATH = SQL_DIR / "schema.sql"
QUERIES_PATH = SQL_DIR / "queries.sql"
DB_PATH = Path(os.environ.get("WORLDCUP_DB", str(ROOT / "worldcup.db")))

# --- Network tuning -------------------------------------------------------
HTTP_TIMEOUT = 30          # seconds per request
HTTP_RETRIES = 3           # total attempts before giving up
HTTP_BACKOFF = 1.5         # seconds; doubles after each failed attempt
USER_AGENT = "world-cup-data/1.0"

# --- Data-quality thresholds ---------------------------------------------
# Floor for the World Cup finals match count; anything lower means a truncated
# or wrong download. 22 tournaments have been played (1930-2022); ~964 matches.
MIN_WC_MATCHES = 900

# --- SQLite read-only DSN -------------------------------------------------
def readonly_dsn(db_path: Path = DB_PATH) -> str:
    """URI that opens the database in read-only mode (use with uri=True)."""
    return f"file:{db_path}?mode=ro"


def setup_logging(level: int = logging.INFO) -> None:
    """Configure plain-message logging once, for use by CLI entry points."""
    logging.basicConfig(level=level, format="%(message)s")
