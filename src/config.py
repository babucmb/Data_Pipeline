"""Central configuration. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = Path(os.getenv("PIPELINE_DB", BASE_DIR / "data" / "pipeline.db"))
OUTPUT_DIR = Path(os.getenv("PIPELINE_OUT", BASE_DIR / "outputs"))

# Books come from the free Open Library search API (no API key needed).
BOOKS_API_URL = os.getenv("BOOKS_API_URL", "https://openlibrary.org/search.json")

# Scores source: an https:// URL (e.g. a raw.githubusercontent.com link to your
# scores.json) OR a local file path. Defaults to the bundled sample file.
SCORES_SOURCE = os.getenv("SCORES_SOURCE", str(BASE_DIR / "data" / "scores.json"))

HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))
