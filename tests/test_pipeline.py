import csv
import json

import pytest

from src import analytics, api_client, db, importers, cli


# ---------- helpers ----------
class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    def get(self, url, params=None, timeout=None):
        return FakeResponse(self.payload, self.status)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_schema(c)
    yield c
    c.close()


# ---------- API / books ----------
def test_parse_book_handles_missing_fields():
    assert api_client.parse_book({"key": "/works/1", "title": "A"}) == {
        "source_key": "/works/1", "title": "A", "author": "Unknown", "publication_year": None}
    assert api_client.parse_book({"title": "no key"}) is None


def test_fetch_books_skips_malformed_records():
    payload = {"docs": [
        {"key": "/works/1", "title": "Good", "author_name": ["Ann"], "first_publish_year": 1999},
        {"key": "", "title": "Bad"},
    ]}
    books = api_client.fetch_books("x", session=FakeSession(payload))
    assert len(books) == 1 and books[0]["author"] == "Ann"


def test_fetch_books_empty_result_is_ok():
    assert api_client.fetch_books("x", session=FakeSession({"docs": []})) == []


def test_fetch_books_bad_shape_raises():
    with pytest.raises(api_client.ApiError):
        api_client.fetch_books("x", session=FakeSession({"oops": 1}))


def test_http_error_becomes_api_error():
    with pytest.raises(api_client.ApiError):
        api_client.get_json("http://x", session=FakeSession({}, status=500))


# ---------- DB ----------
def test_book_upsert_is_idempotent(conn):
    books = [{"source_key": "/works/1", "title": "A", "author": "X", "publication_year": 2000}]
    first = db.upsert_books(conn, books)
    second = db.upsert_books(conn, books)
    assert first["inserted"] == 1 and second["inserted"] == 0 and second["updated"] == 1
    assert conn.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 1


def test_check_constraint_rejects_bad_year(conn):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        db.upsert_books(conn, [{"source_key": "k", "title": "T", "author": "A",
                                "publication_year": 5}])


def test_sql_injection_string_is_stored_as_plain_text(conn):
    evil = "Robert'); DROP TABLE users;--"
    db.upsert_users(conn, [{"name": evil, "email": "a@b.com"}])
    assert conn.execute("SELECT name FROM users").fetchone()[0] == evil


# ---------- CSV import ----------
def _write_csv(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerows(rows)


def test_csv_import_rejects_bad_rows_and_dedupes(conn, tmp_path):
    src = tmp_path / "u.csv"
    _write_csv(src, [
        ["name", "email"],
        ["Ann", "ann@x.com"],
        ["Ann Again", "ANN@x.com"],       # same email, different case -> update
        ["Bob", "bob-at-x.com"],          # invalid
        ["", "c@x.com"],                  # missing name
    ])
    rejects = tmp_path / "rej.csv"
    stats = importers.import_users_csv(conn, src, rejects)
    assert stats["inserted"] == 1 and stats["updated"] == 1 and stats["rejected"] == 2
    assert conn.execute("SELECT name FROM users").fetchone()[0] == "Ann Again"
    assert len(list(csv.DictReader(open(rejects)))) == 2


def test_csv_missing_columns_raises(conn, tmp_path):
    src = tmp_path / "u.csv"
    _write_csv(src, [["foo", "bar"], ["1", "2"]])
    with pytest.raises(ValueError):
        importers.import_users_csv(conn, src, tmp_path / "r.csv")


# ---------- analytics ----------
def test_average_and_stats():
    recs = analytics.parse_scores([{"name": "A", "score": 80}, {"name": "B", "score": 100}])
    s = analytics.compute_stats(recs)
    assert s["average"] == 90 and s["highest"][0] == "B"


def test_parse_scores_skips_invalid_and_raises_when_empty():
    recs = analytics.parse_scores([{"name": "A", "score": 50}, {"name": "B", "score": 500},
                                   {"name": "C"}])
    assert len(recs) == 1
    with pytest.raises(ValueError):
        analytics.parse_scores([])


def test_chart_file_is_created(tmp_path):
    out = analytics.plot_scores([("A", 80.0), ("B", 60.0)], 70.0, tmp_path / "c.png")
    assert out.exists() and out.stat().st_size > 1000


def test_load_scores_from_url_uses_api_client():
    payload = {"students": [{"name": "A", "score": 70}]}
    recs = analytics.load_scores("https://example.com/s.json", session=FakeSession(payload))
    assert recs == [("A", 70.0)]


# ---------- CLI end-to-end (offline) ----------
def test_cli_scores_report(tmp_path, capsys):
    src = tmp_path / "s.json"
    src.write_text(json.dumps([{"name": "A", "score": 90}, {"name": "B", "score": 70}]))
    code = cli.main(["scores-report", "--source", str(src), "--out", str(tmp_path / "o.png")])
    assert code == 0 and "Average  : 80.00" in capsys.readouterr().out


def test_cli_returns_1_on_missing_file(tmp_path):
    assert cli.main(["scores-report", "--source", str(tmp_path / "nope.json")]) == 1
