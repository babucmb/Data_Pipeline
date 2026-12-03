"""Fetch student scores, compute the average, and draw a bar chart."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # headless backend: works on servers with no display
import matplotlib.pyplot as plt

from . import api_client

log = logging.getLogger(__name__)


def parse_scores(payload) -> list[tuple[str, float]]:
    """Accept {"students": [...]} or a bare list of {"name", "score"} objects."""
    items = payload.get("students") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("Scores JSON must be a list or an object with a 'students' list")

    records: list[tuple[str, float]] = []
    for i, item in enumerate(items):
        try:
            name = str(item["name"]).strip()
            score = float(item["score"])
        except (KeyError, TypeError, ValueError):
            log.warning("Skipping malformed score record #%d: %r", i, item)
            continue
        if not name or not 0 <= score <= 100:
            log.warning("Skipping out-of-range/blank record #%d: %r", i, item)
            continue
        records.append((name, score))
    if not records:
        raise ValueError("No valid score records found")
    return records


def load_scores(source: str, session=None) -> list[tuple[str, float]]:
    """`source` is an http(s) URL (fetched via the API client) or a local file path."""
    if source.lower().startswith(("http://", "https://")):
        payload = api_client.get_json(source, session=session)
    else:
        payload = json.loads(Path(source).read_text(encoding="utf-8"))
    return parse_scores(payload)


def compute_stats(records: list[tuple[str, float]]) -> dict:
    scores = [s for _, s in records]
    best = max(records, key=lambda r: r[1])
    worst = min(records, key=lambda r: r[1])
    return {
        "count": len(scores),
        "average": sum(scores) / len(scores),
        "highest": best,
        "lowest": worst,
    }


def plot_scores(records: list[tuple[str, float]], average: float,
                out_path: Path | str) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    names = [n for n, _ in records]
    scores = [s for _, s in records]

    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.bar(names, scores, color="#4C72B0")
    ax.axhline(average, color="#C44E52", linestyle="--", linewidth=1.5,
               label=f"Average = {average:.2f}")
    ax.bar_label(bars, fmt="%.0f", padding=2)
    ax.set_xlabel("Student")
    ax.set_ylabel("Test score")
    ax.set_title("Student Test Scores")
    ax.set_ylim(0, 105)
    ax.legend()
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path
