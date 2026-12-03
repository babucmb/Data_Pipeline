"""Command-line entry point.  Usage:  python -m src.cli <command> [options]"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import analytics, api_client, config, db, importers

log = logging.getLogger("pipeline")


def _print_table(headers: list[str], rows: list[tuple]) -> None:
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)] if rows else [len(h) for h in headers]
    line = " | ".join(h.ljust(w) for h, w in zip(headers, widths))
    print(line)
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(" | ".join(str(x if x is not None else "-").ljust(w) for x, w in zip(r, widths)))


def cmd_init_db(args) -> int:
    with db.connect(args.db) as conn:
        db.init_schema(conn)
    print(f"Database ready at {args.db}")
    return 0


def cmd_fetch_books(args) -> int:
    books = api_client.fetch_books(args.query, limit=args.limit)
    conn = db.connect(args.db)
    try:
        db.init_schema(conn)
        stats = db.upsert_books(conn, books)
        print(f"Books  -> received={stats['received']} inserted={stats['inserted']} "
              f"updated={stats['updated']}")
        print()
        rows = [(r["title"], r["author"], r["publication_year"])
                for r in db.list_books(conn, limit=args.show)]
        _print_table(["Title", "Author", "Year"], rows)
    finally:
        conn.close()
    return 0


def cmd_import_csv(args) -> int:
    conn = db.connect(args.db)
    try:
        db.init_schema(conn)
        reject_path = Path(args.rejects)
        stats = importers.import_users_csv(conn, args.csv_path, reject_path)
        print(f"Users  -> received={stats['received']} inserted={stats['inserted']} "
              f"updated={stats['updated']} rejected={stats['rejected']}")
        if stats["rejected"]:
            print(f"Rejected rows written to {reject_path}")
        print()
        rows = [(r["id"], r["name"], r["email"]) for r in db.list_users(conn, limit=args.show)]
        _print_table(["ID", "Name", "Email"], rows)
    finally:
        conn.close()
    return 0


def cmd_scores_report(args) -> int:
    records = analytics.load_scores(args.source)
    stats = analytics.compute_stats(records)
    out = analytics.plot_scores(records, stats["average"], args.out)
    print(f"Students : {stats['count']}")
    print(f"Average  : {stats['average']:.2f}")
    print(f"Highest  : {stats['highest'][0]} ({stats['highest'][1]:.0f})")
    print(f"Lowest   : {stats['lowest'][0]} ({stats['lowest'][1]:.0f})")
    print(f"Chart saved to {out}")
    return 0


def cmd_run_all(args) -> int:
    for step, ns in (
        (cmd_fetch_books, argparse.Namespace(db=args.db, query=args.query, limit=args.limit, show=5)),
        (cmd_import_csv, argparse.Namespace(db=args.db, csv_path=args.csv_path,
                                            rejects=args.rejects, show=5)),
        (cmd_scores_report, argparse.Namespace(source=args.source, out=args.out)),
    ):
        print(f"\n===== {step.__name__.replace('cmd_', '').replace('_', '-')} =====")
        code = step(ns)
        if code:
            return code
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pipeline", description="API -> SQLite -> analytics pipeline")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument("--db", default=str(config.DB_PATH), help="SQLite file path")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="create tables").set_defaults(func=cmd_init_db)

    s = sub.add_parser("fetch-books", help="Task 1: fetch books from API into SQLite")
    s.add_argument("--query", default="python programming")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--show", type=int, default=10, help="rows to print")
    s.set_defaults(func=cmd_fetch_books)

    s = sub.add_parser("import-csv", help="Task 3: import users CSV into SQLite")
    s.add_argument("csv_path", nargs="?", default=str(config.BASE_DIR / "data" / "users.csv"))
    s.add_argument("--rejects", default=str(config.OUTPUT_DIR / "rejected_rows.csv"))
    s.add_argument("--show", type=int, default=10)
    s.set_defaults(func=cmd_import_csv)

    s = sub.add_parser("scores-report", help="Task 2: average + bar chart of test scores")
    s.add_argument("--source", default=config.SCORES_SOURCE, help="URL or local JSON path")
    s.add_argument("--out", default=str(config.OUTPUT_DIR / "scores.png"))
    s.set_defaults(func=cmd_scores_report)

    s = sub.add_parser("run-all", help="run every task in order")
    s.add_argument("--query", default="python programming")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--csv-path", default=str(config.BASE_DIR / "data" / "users.csv"))
    s.add_argument("--rejects", default=str(config.OUTPUT_DIR / "rejected_rows.csv"))
    s.add_argument("--source", default=config.SCORES_SOURCE)
    s.add_argument("--out", default=str(config.OUTPUT_DIR / "scores.png"))
    s.set_defaults(func=cmd_run_all)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        return args.func(args)
    except api_client.ApiError as exc:
        log.error("API problem: %s", exc)
    except (FileNotFoundError, ValueError) as exc:
        log.error("Input problem: %s", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
