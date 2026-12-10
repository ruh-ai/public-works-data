import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATABASE_URL = os.environ.get("PWORKS_DATABASE_URL", "postgresql://pw:pw@localhost:5432/pworks")
DATA_DIR = Path(os.environ.get("PWORKS_DATA_DIR", ROOT / "var"))
SOURCES_DIR = Path(os.environ.get("PWORKS_SOURCES_DIR", ROOT / "data" / "sources"))
USER_AGENT = os.environ.get(
    "PWORKS_USER_AGENT",
    "RuhBidBot/0.1 (construction bid aggregator; contact: bids@ruh.ai)",
)
# Minimum seconds between requests to the same host.
PER_HOST_DELAY = float(os.environ.get("PWORKS_PER_HOST_DELAY", "1.0"))
SAM_API_KEY = os.environ.get("SAM_API_KEY", "")
# Download document files (free sources only). Text is extracted and kept; originals expire.
DOWNLOAD_DOCS = os.environ.get("PWORKS_DOWNLOAD_DOCS", "0") == "1"
DOC_MAX_BYTES = int(os.environ.get("PWORKS_DOC_MAX_BYTES", str(200 * 1024 * 1024)))
