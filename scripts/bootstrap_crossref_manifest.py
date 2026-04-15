#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperfetch.common import build_output_path, regenerate_summary, strip_html_markup, write_manifest
from paperfetch.net import REQUEST_TIMEOUT


CROSSREF_USER_AGENT = "open-conference-paper-fetcher/0.1 (mailto:noreply@example.com)"


def fetch_crossref_items(container_title: str, start_date: str, end_date: str, rows: int) -> list[dict]:
    response = requests.get(
        "https://api.crossref.org/works",
        params={
            "query.container-title": container_title,
            "rows": rows,
            "filter": f"from-pub-date:{start_date},until-pub-date:{end_date}",
        },
        headers={"User-Agent": CROSSREF_USER_AGENT},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["message"]["items"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bootstrap a manifest from Crossref metadata.")
    parser.add_argument("--root", required=True, type=Path, help="Output root directory.")
    parser.add_argument("--conference", required=True, help="Conference name.")
    parser.add_argument("--year", required=True, type=int, help="Conference year.")
    parser.add_argument("--container-title", required=True, help="Crossref container title to query.")
    parser.add_argument("--from-date", required=True, help="Crossref query start date (YYYY-MM-DD).")
    parser.add_argument("--until-date", required=True, help="Crossref query end date (YYYY-MM-DD).")
    parser.add_argument(
        "--match-mode",
        choices=["exact", "prefix"],
        default="exact",
        help="How to compare returned container titles.",
    )
    parser.add_argument("--rows", type=int, default=300, help="Crossref page size.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.root.mkdir(parents=True, exist_ok=True)

    items = fetch_crossref_items(
        args.container_title,
        args.from_date,
        args.until_date,
        args.rows,
    )

    rows_by_doi: dict[str, dict] = {}
    for item in items:
        container = ((item.get("container-title") or [""])[0]).strip()
        if args.match_mode == "exact":
            matches = container.lower() == args.container_title.lower()
        else:
            matches = container.lower().startswith(args.container_title.lower())
        if not matches:
            continue

        doi = (item.get("DOI") or "").strip()
        title = strip_html_markup((item.get("title") or [""])[0])
        if not doi or not title:
            continue

        rows_by_doi[doi] = {
            "conference": args.conference,
            "year": str(args.year),
            "title": title,
            "status": "pending",
            "note": f"Discovered from Crossref ({container}); awaiting open-version recovery",
            "doi": doi,
            "landing_url": f"https://doi.org/{doi}",
            "pdf_url": "",
            "output_path": str(build_output_path(args.root, args.conference, args.year, title)),
        }

    manifest_path = args.root / args.conference / str(args.year) / "manifest.csv"
    rows = sorted(rows_by_doi.values(), key=lambda row: row["title"].lower())
    write_manifest(manifest_path, rows)
    regenerate_summary(args.root)
    print(f"wrote {len(rows)} rows to {manifest_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
