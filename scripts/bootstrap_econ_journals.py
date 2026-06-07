#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Iterable

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperfetch.common import build_output_path, load_manifest, regenerate_summary, strip_html_markup, write_manifest
from paperfetch.econ_journals import (
    ECON_JOURNALS,
    TIER_LABELS,
    TIER_ORDER,
    JournalSpec,
    normalize_journal_title,
    normalize_tier,
    spec_exactly_matches_filter,
    spec_matches_filter,
)
from paperfetch.net import REQUEST_TIMEOUT


CROSSREF_API_URL = "https://api.crossref.org/works"
CROSSREF_JOURNALS_API_URL = "https://api.crossref.org/journals"
DEFAULT_USER_AGENT = "open-conference-paper-fetcher/0.1 (mailto:noreply@example.com)"
DEFAULT_ITEM_TYPES = ("journal-article", "proceedings-article")


def crossref_user_agent(mailto: str | None) -> str:
    if mailto:
        return f"open-conference-paper-fetcher/0.1 (mailto:{mailto})"
    env_mailto = os.environ.get("CROSSREF_MAILTO", "").strip()
    if env_mailto:
        return f"open-conference-paper-fetcher/0.1 (mailto:{env_mailto})"
    return DEFAULT_USER_AGENT


def date_parts_year(item: dict) -> int | None:
    for key in ("published-print", "published-online", "published", "issued"):
        parts = ((item.get(key) or {}).get("date-parts") or [])
        if parts and parts[0]:
            try:
                return int(parts[0][0])
            except (TypeError, ValueError):
                continue
    return None


def date_parts_string(item: dict) -> str:
    for key in ("published-print", "published-online", "published", "issued"):
        parts = ((item.get(key) or {}).get("date-parts") or [])
        if not parts or not parts[0]:
            continue
        values = [str(value) for value in parts[0] if value is not None]
        if values:
            return "-".join(values)
    return ""


def item_container_titles(item: dict) -> list[str]:
    return [title.strip() for title in (item.get("container-title") or []) if title and title.strip()]


def item_matches_journal(item: dict, spec: JournalSpec) -> bool:
    containers = item_container_titles(item)
    if not containers:
        return False
    match_titles = spec.normalized_match_titles
    return any(normalize_journal_title(container) in match_titles for container in containers)


def fetch_crossref_items(
    query_title: str,
    from_date: str,
    until_date: str,
    rows: int,
    mailto: str | None,
) -> list[dict]:
    response = requests.get(
        CROSSREF_API_URL,
        params={
            "query.container-title": query_title,
            "rows": rows,
            "filter": f"from-pub-date:{from_date},until-pub-date:{until_date}",
            "sort": "published",
            "order": "desc",
        },
        headers={"User-Agent": crossref_user_agent(mailto)},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["message"]["items"]


def fetch_crossref_issn_items(
    issn: str,
    from_date: str,
    until_date: str,
    rows: int,
    mailto: str | None,
) -> list[dict]:
    response = requests.get(
        f"{CROSSREF_JOURNALS_API_URL}/{issn}/works",
        params={
            "rows": rows,
            "filter": f"from-pub-date:{from_date},until-pub-date:{until_date}",
            "sort": "published",
            "order": "desc",
        },
        headers={"User-Agent": crossref_user_agent(mailto)},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["message"]["items"]


def resolve_crossref_issns(spec: JournalSpec, mailto: str | None) -> list[str]:
    issns: list[str] = []
    seen: set[str] = set()
    match_titles = spec.normalized_match_titles

    for query_title in spec.query_titles:
        response = requests.get(
            CROSSREF_JOURNALS_API_URL,
            params={"query": query_title, "rows": 10},
            headers={"User-Agent": crossref_user_agent(mailto)},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        for item in response.json()["message"]["items"]:
            title = item.get("title") or ""
            if normalize_journal_title(title) not in match_titles:
                continue
            for issn in item.get("ISSN") or []:
                if issn and issn not in seen:
                    seen.add(issn)
                    issns.append(issn)
        if issns:
            break

    return issns


def select_journals(tiers: list[str], journal_filters: list[str]) -> list[JournalSpec]:
    tier_set = {normalize_tier(tier) for tier in tiers}
    specs = [spec for spec in ECON_JOURNALS if not tier_set or spec.tier in tier_set]
    if journal_filters:
        exact_specs = [
            spec
            for spec in specs
            if any(spec_exactly_matches_filter(spec, journal_filter) for journal_filter in journal_filters)
        ]
        if exact_specs:
            specs = exact_specs
        else:
            specs = [
                spec
                for spec in specs
                if any(spec_matches_filter(spec, journal_filter) for journal_filter in journal_filters)
            ]
    return sorted(specs, key=lambda spec: (TIER_ORDER.index(spec.tier), spec.title.lower()))


def row_from_crossref_item(root: Path, spec: JournalSpec, item: dict, year: int) -> dict | None:
    doi = (item.get("DOI") or "").strip()
    title = strip_html_markup((item.get("title") or [""])[0])
    if not doi or not title:
        return None

    containers = item_container_titles(item)
    container = containers[0] if containers else spec.title
    published_date = date_parts_string(item)
    landing_url = (item.get("URL") or f"https://doi.org/{doi}").strip()
    output_path = build_output_path(root, spec.code, year, title)
    note_parts = [
        f"journal={spec.title}",
        f"tier={TIER_LABELS[spec.tier]}",
        f"container={container}",
    ]
    if published_date:
        note_parts.append(f"published={published_date}")
    note_parts.append("discovered from Crossref; awaiting open-version recovery")

    return {
        "conference": spec.code,
        "year": str(year),
        "title": title,
        "status": "pending",
        "note": "; ".join(note_parts),
        "doi": doi,
        "landing_url": landing_url,
        "pdf_url": "",
        "output_path": str(output_path),
    }


def merge_rows(existing_rows: list[dict], new_rows: list[dict]) -> list[dict]:
    merged_by_doi: dict[str, dict] = {}
    for row in existing_rows:
        doi = (row.get("doi") or "").strip().lower()
        key = doi or f"title:{row.get('title', '').strip().lower()}"
        merged_by_doi[key] = row

    for row in new_rows:
        doi = (row.get("doi") or "").strip().lower()
        key = doi or f"title:{row.get('title', '').strip().lower()}"
        if key in merged_by_doi:
            current = merged_by_doi[key]
            preserved = current.copy()
            for field in ("title", "landing_url", "doi", "output_path"):
                if row.get(field):
                    preserved[field] = row[field]
            if current.get("status") in {"", "pending", "error", "skipped"}:
                preserved["note"] = row.get("note", current.get("note", ""))
            merged_by_doi[key] = preserved
        else:
            merged_by_doi[key] = row

    return sorted(merged_by_doi.values(), key=lambda row: row.get("title", "").lower())


def bootstrap_journal(
    root: Path,
    spec: JournalSpec,
    from_year: int,
    until_year: int,
    rows_per_query: int,
    mailto: str | None,
    item_types: Iterable[str],
    request_sleep: float,
) -> list[dict]:
    from_date = f"{from_year}-01-01"
    until_date = f"{until_year}-12-31"
    rows_by_doi: dict[str, dict] = {}
    item_type_set = set(item_types)

    issns = resolve_crossref_issns(spec, mailto)
    if issns:
        lookup_values = [("issn", issn) for issn in issns]
    else:
        lookup_values = [("title", query_title) for query_title in spec.query_titles]

    for lookup_type, lookup_value in lookup_values:
        if lookup_type == "issn":
            items = fetch_crossref_issn_items(lookup_value, from_date, until_date, rows_per_query, mailto)
        else:
            items = fetch_crossref_items(lookup_value, from_date, until_date, rows_per_query, mailto)
        for item in items:
            if item_type_set and item.get("type") not in item_type_set:
                continue
            if not item_matches_journal(item, spec):
                continue
            year = date_parts_year(item)
            if year is None or year < from_year or year > until_year:
                continue
            row = row_from_crossref_item(root, spec, item, year)
            if row:
                rows_by_doi[row["doi"].lower()] = row
        if request_sleep > 0:
            time.sleep(request_sleep)

    return sorted(rows_by_doi.values(), key=lambda row: (row["year"], row["title"].lower()))


def print_journal_list(specs: list[JournalSpec]) -> None:
    for spec in specs:
        print(f"{TIER_LABELS[spec.tier]:7} {spec.code:70} {spec.title}", flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bootstrap Crossref manifests for economics and finance journals.")
    parser.add_argument("--root", type=Path, help="Output root directory.")
    parser.add_argument("--from-year", type=int, help="First publication year to include.")
    parser.add_argument("--until-year", type=int, help="Last publication year to include.")
    parser.add_argument("--tier", nargs="*", default=[], help="Optional tier filter: TOP A+ A A- B.")
    parser.add_argument("--journal", nargs="*", default=[], help="Optional journal title/code filters.")
    parser.add_argument("--list-journals", action="store_true", help="Print configured journals and exit.")
    parser.add_argument("--max-journals", type=int, default=0, help="Optional cap for smoke tests.")
    parser.add_argument("--rows-per-query", type=int, default=1000, help="Crossref rows per query.")
    parser.add_argument("--mailto", help="Email for Crossref polite-pool User-Agent.")
    parser.add_argument("--types", nargs="*", default=list(DEFAULT_ITEM_TYPES), help="Crossref item types to include.")
    parser.add_argument("--sleep", type=float, default=0.1, help="Delay between Crossref queries.")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing manifests instead of merging.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch metadata but do not write manifests.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    specs = select_journals(args.tier, args.journal)
    if args.max_journals > 0:
        specs = specs[: args.max_journals]

    if args.list_journals:
        print_journal_list(specs)
        return 0

    if not args.root:
        raise SystemExit("--root is required unless --list-journals is used")
    if not args.from_year or not args.until_year:
        raise SystemExit("--from-year and --until-year are required")
    if args.from_year > args.until_year:
        raise SystemExit("--from-year must be <= --until-year")

    args.root.mkdir(parents=True, exist_ok=True)
    print(f"selected journals: {len(specs)}", flush=True)

    total_rows = 0
    for index, spec in enumerate(specs, start=1):
        rows = bootstrap_journal(
            root=args.root,
            spec=spec,
            from_year=args.from_year,
            until_year=args.until_year,
            rows_per_query=args.rows_per_query,
            mailto=args.mailto,
            item_types=args.types,
            request_sleep=args.sleep,
        )
        total_rows += len(rows)
        print(f"[{index}/{len(specs)}] {spec.code}: {len(rows)} Crossref rows", flush=True)

        if args.dry_run:
            continue

        rows_by_year: dict[str, list[dict]] = {}
        for row in rows:
            rows_by_year.setdefault(row["year"], []).append(row)

        for year, year_rows in rows_by_year.items():
            manifest_path = args.root / spec.code / year / "manifest.csv"
            if manifest_path.exists() and not args.overwrite:
                year_rows = merge_rows(load_manifest(manifest_path), year_rows)
            write_manifest(manifest_path, year_rows)

    if not args.dry_run:
        regenerate_summary(args.root)
    print(f"total Crossref rows: {total_rows}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0)
