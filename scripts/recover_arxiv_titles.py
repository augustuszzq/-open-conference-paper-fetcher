#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperfetch.arxiv import fetch_arxiv_entries, pick_matching_arxiv_entry
from paperfetch.common import iter_manifest_paths, load_manifest, regenerate_summary, strip_html_markup, write_manifest
from paperfetch.net import resolve_to_pdf_bytes
from paperfetch.open_metadata import fetch_openalex_work


RECOVERABLE_STATUSES = {"pending", "error", "skipped"}


def recover_row_with_arxiv(task: tuple[Path, int, dict]) -> tuple[Path, int, dict]:
    manifest_path, index, row = task
    doi = row.get("doi", "").strip()
    if not doi:
        row["note"] = "No DOI available for arXiv title search"
        return manifest_path, index, row

    title = row.get("title", "").strip()
    authors: list[str] = []
    try:
        work = fetch_openalex_work(doi)
        title = strip_html_markup(work.get("display_name") or title)
        row["title"] = title
        authors = [
            authorship.get("author", {}).get("display_name", "").strip()
            for authorship in (work.get("authorships") or [])
            if authorship.get("author", {}).get("display_name")
        ]
        time.sleep(0.15)
    except Exception as exc:  # noqa: BLE001
        row["note"] = f"OpenAlex metadata lookup failed before arXiv search: {exc}"
        return manifest_path, index, row

    try:
        query, entries = fetch_arxiv_entries(title)
    except Exception as exc:  # noqa: BLE001
        row["note"] = f"arXiv query failed: {exc}"
        return manifest_path, index, row

    match, reason = pick_matching_arxiv_entry(title, authors, entries)
    if not match:
        row["note"] = f"arXiv query `{query}` -> {reason}"
        return manifest_path, index, row

    pdf_url = match.get("pdf_url", "")
    if not pdf_url:
        row["note"] = f"arXiv query `{query}` -> matched entry had no PDF link"
        return manifest_path, index, row

    try:
        pdf_bytes, final_url = resolve_to_pdf_bytes(pdf_url)
        if not pdf_bytes:
            row["note"] = f"arXiv query `{query}` -> could not resolve PDF bytes"
            return manifest_path, index, row
    except Exception as exc:  # noqa: BLE001
        row["note"] = f"arXiv query `{query}` -> {exc}"
        return manifest_path, index, row

    output_path = Path(row["output_path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    row["status"] = "downloaded"
    row["pdf_url"] = final_url or pdf_url
    row["note"] = f"Recovered from arXiv title/author match: {final_url or pdf_url}"
    return manifest_path, index, row


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recover unresolved manifest rows by arXiv title/author matching.")
    parser.add_argument("--root", required=True, type=Path, help="Root directory containing conference folders.")
    parser.add_argument("--include", nargs="*", default=[], help="Optional conference filter.")
    parser.add_argument("--max-tasks", type=int, default=0, help="Optional cap for dry runs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest_rows = {path: load_manifest(path) for path in iter_manifest_paths(args.root, args.include)}
    tasks: list[tuple[Path, int, dict]] = []
    for manifest_path, rows in manifest_rows.items():
        for index, row in enumerate(rows):
            if row.get("status") in RECOVERABLE_STATUSES and row.get("doi", "").strip():
                tasks.append((manifest_path, index, row.copy()))

    if args.max_tasks > 0:
        tasks = tasks[: args.max_tasks]

    print(f"arXiv title-search targets: {len(tasks)}", flush=True)

    recovered = 0
    for completed, task in enumerate(tasks, start=1):
        manifest_path, index, updated_row = recover_row_with_arxiv(task)
        manifest_rows[manifest_path][index] = updated_row
        if updated_row.get("status") == "downloaded":
            recovered += 1
        print(
            f"[{completed}/{len(tasks)}] {updated_row.get('status')} {updated_row.get('doi')} "
            f"{updated_row.get('title', '')[:90]}",
            flush=True,
        )

    for manifest_path, rows in manifest_rows.items():
        write_manifest(manifest_path, rows)
    regenerate_summary(args.root)
    print(f"recovered via arXiv title search: {recovered}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
