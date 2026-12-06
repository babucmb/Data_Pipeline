"""HTTP layer: a resilient session (timeouts + retries + backoff) and book parsing."""
# api client opertions
from __future__ import annotations

import logging
from typing import Any, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

log = logging.getLogger(__name__)


class ApiError(Exception):
    """Raised when an external API call fails or returns unusable data."""


def build_session(retries: int = 3, backoff: float = 0.5) -> requests.Session:
    """Session that retries transient failures with exponential backoff."""
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        status=retries,
        backoff_factor=backoff,  # sleeps 0.5s, 1s, 2s ...
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "data-pipeline/1.0 (learning project)"})
    return session


def get_json(url: str, params: Optional[dict] = None,
             session: Optional[requests.Session] = None,
             timeout: float = config.HTTP_TIMEOUT) -> Any:
    """GET a URL and return parsed JSON. Always uses a timeout; always checks status."""
    session = session or build_session()
    try:
        response = session.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ApiError(f"Request to {url} failed: {exc}") from exc


def parse_book(doc: dict) -> Optional[dict]:
    """Turn one Open Library record into our schema. Returns None if unusable."""
    key = (doc.get("key") or "").strip()
    title = (doc.get("title") or "").strip()
    if not key or not title:
        return None

    authors = doc.get("author_name") or []
    author = authors[0].strip() if authors and isinstance(authors[0], str) else "Unknown"

    year = doc.get("first_publish_year")
    year = year if isinstance(year, int) and 1000 <= year <= 2100 else None

    return {"source_key": key, "title": title, "author": author or "Unknown",
            "publication_year": year}


def fetch_books(query: str, limit: int = 20,
                session: Optional[requests.Session] = None) -> list[dict]:
    """Fetch books matching `query` from the REST API."""
    params = {
        "q": query,
        "limit": limit,
        "fields": "key,title,author_name,first_publish_year",
    }
    payload = get_json(config.BOOKS_API_URL, params=params, session=session)
    docs = payload.get("docs") if isinstance(payload, dict) else None
    if not isinstance(docs, list):
        raise ApiError("Unexpected response shape: 'docs' list missing")

    books = [b for b in (parse_book(d) for d in docs if isinstance(d, dict)) if b]
    skipped = len(docs) - len(books)
    if skipped:
        log.warning("Skipped %d malformed book record(s)", skipped)
    log.info("Fetched %d valid book(s) for query %r", len(books), query)
    return books
