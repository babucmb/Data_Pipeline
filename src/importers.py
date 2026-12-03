"""CSV -> SQLite import with per-row validation. Bad rows are rejected, not fatal."""
from __future__ import annotations

import csv
import logging
import re
import sqlite3
from pathlib import Path
from typing import Optional

from . import db

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
REQUIRED_COLUMNS = {"name", "email"}


def validate_user_row(row: dict) -> tuple[Optional[dict], Optional[str]]:
    """Return (clean_row, None) if valid, else (None, reason)."""
    name = " ".join((row.get("name") or "").split())   # trim + collapse spaces
    email = (row.get("email") or "").strip().lower()    # normalize case
    if not name:
        return None, "missing name"
    if not email:
        return None, "missing email"
    if not EMAIL_RE.match(email):
        return None, "invalid email format"
    return {"name": name, "email": email}, None


def import_users_csv(conn: sqlite3.Connection, csv_path: Path | str,
                     reject_path: Path | str) -> dict:
    csv_path, reject_path = Path(csv_path), Path(reject_path)
    valid: list[dict] = []
    rejected: list[tuple] = []

    with csv_path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = {(h or "").strip().lower() for h in (reader.fieldnames or [])}
        if not REQUIRED_COLUMNS <= headers:
            raise ValueError(
                f"CSV must contain columns {sorted(REQUIRED_COLUMNS)}; found {sorted(headers)}"
            )
        for line_no, raw in enumerate(reader, start=2):  # line 1 is the header
            row = {(k or "").strip().lower(): v for k, v in raw.items()}
            clean, reason = validate_user_row(row)
            if clean:
                valid.append(clean)
            else:
                rejected.append((line_no, row.get("name", ""), row.get("email", ""), reason))

    stats = db.upsert_users(conn, valid) if valid else {"received": 0, "inserted": 0, "updated": 0}
    stats["rejected"] = len(rejected)

    if rejected:
        reject_path.parent.mkdir(parents=True, exist_ok=True)
        with reject_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["line_number", "name", "email", "reason"])
            writer.writerows(rejected)
        log.warning("%d row(s) rejected -> %s", len(rejected), reject_path)
    return stats
