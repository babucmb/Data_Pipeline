"""SQLite layer: schema with constraints, idempotent upserts, parameterized SQL only."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key       TEXT    NOT NULL UNIQUE,          -- Open Library id, e.g. /works/OL123W
    title            TEXT    NOT NULL CHECK (length(trim(title)) > 0),
    author           TEXT    NOT NULL DEFAULT 'Unknown',
    publication_year INTEGER CHECK (publication_year IS NULL
                                    OR publication_year BETWEEN 1000 AND 2100),
    fetched_at       TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
CREATE INDEX IF NOT EXISTS idx_books_year   ON books(publication_year);

CREATE TABLE IF NOT EXISTS users (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email      TEXT NOT NULL UNIQUE COLLATE NOCASE,    -- case-insensitive uniqueness
    created_at TEXT NOT NULL
);
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # readers don't block the writer
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    with conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _count(conn: sqlite3.Connection, table: str) -> int:
    # `table` is only ever a hard-coded literal from this module, never user input.
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def upsert_books(conn: sqlite3.Connection, books: Iterable[dict]) -> dict:
    """Insert new books, update existing ones. Safe to run repeatedly."""
    now = _now()
    rows = [(b["source_key"], b["title"], b["author"], b["publication_year"], now)
            for b in books]
    before = _count(conn, "books")
    with conn:  # one transaction: all rows succeed or none do
        conn.executemany(
            """
            INSERT INTO books (source_key, title, author, publication_year, fetched_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                title            = excluded.title,
                author           = excluded.author,
                publication_year = excluded.publication_year,
                fetched_at       = excluded.fetched_at
            """,
            rows,
        )
    inserted = _count(conn, "books") - before
    return {"received": len(rows), "inserted": inserted, "updated": len(rows) - inserted}


def upsert_users(conn: sqlite3.Connection, users: Iterable[dict]) -> dict:
    """Insert new users, update the name of existing emails."""
    now = _now()
    rows = [(u["name"], u["email"], now) for u in users]
    before = _count(conn, "users")
    with conn:
        conn.executemany(
            """
            INSERT INTO users (name, email, created_at) VALUES (?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET name = excluded.name
            """,
            rows,
        )
    inserted = _count(conn, "users") - before
    return {"received": len(rows), "inserted": inserted, "updated": len(rows) - inserted}


def list_books(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT title, author, publication_year FROM books "
        "ORDER BY publication_year IS NULL, publication_year, title LIMIT ?",
        (limit,),
    ).fetchall()


def list_users(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, name, email FROM users ORDER BY id LIMIT ?", (limit,)
    ).fetchall()
