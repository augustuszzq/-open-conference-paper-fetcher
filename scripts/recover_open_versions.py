#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperfetch.common import iter_manifest_paths, load_manifest, regenerate_summary, strip_html_markup, write_manifest
from paperfetch.net import resolve_to_pdf_bytes
from paperfetch.open_metadata import (
    fetch_openalex_work,
    fetch_semanticscholar_paper,
    fetch_unpaywall_work,
    iter_candidate_urls,
    iter_semanticscholar_candidate_urls,
    iter_unpaywall_candidate_urls,
)


RECOVERABLE_STATUSES = {"pending", "error", "skipped"}


def recover_row(task: tuple[Path, int, dict, str]) -> tuple[Path, int, dict]:
    manifest_path, index, row, unpaywall_email = task
    doi = row.get("doi", "").strip()
    if not doi:
        row["note"] = "No DOI available for open-version lookup"
        return manifest_path, index, row

    candidate_failures: list[str] = []
    status_notes: list[str] = []

    try:
        work = fetch_openalex_work(doi)
        time.sleep(0.15)
        row["title"] = strip_html_markup(work.get("display_name") or row.get("title", ""))
        candidates = list(iter_candidate_urls(work))
        if not candidates:
            status_notes.append("No non-ACM open-version candidates in OpenAlex")
    except Exception as exc:  # noqa: BLE001
        work = {}
        candidates = []
        status_notes.append(f"OpenAlex lookup failed: {exc}")

    for candidate in candidates:
        try:
            pdf_bytes, final_url = resolve_to_pdf_bytes(candidate)
            if not pdf_bytes:
                continue
            output_path = Path(row["output_path"])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(pdf_bytes)
            row["status"] = "downloaded"
            row["pdf_url"] = final_url or candidate
            row["note"] = f"Recovered from open version: {final_url or candidate}"
            return manifest_path, index, row
        except Exception as exc:  # noqa: BLE001
            candidate_failures.append(f"{candidate} -> {exc}")

    if unpaywall_email:
        try:
            work = fetch_unpaywall_work(doi, unpaywall_email)
            time.sleep(0.15)
            candidates = list(iter_unpaywall_candidate_urls(work))
            if not candidates:
                status_notes.append("No open-version candidates in Unpaywall")
        except Exception as exc:  # noqa: BLE001
            candidates = []
            status_notes.append(f"Unpaywall lookup failed: {exc}")

        for candidate in candidates:
            try:
                pdf_bytes, final_url = resolve_to_pdf_bytes(candidate)
                if not pdf_bytes:
                    continue
                output_path = Path(row["output_path"])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(pdf_bytes)
                row["status"] = "downloaded"
                row["pdf_url"] = final_url or candidate
                row["note"] = f"Recovered from Unpaywall open version: {final_url or candidate}"
                return manifest_path, index, row
            except Exception as exc:  # noqa: BLE001
                candidate_failures.append(f"{candidate} -> {exc}")

    try:
        paper = fetch_semanticscholar_paper(doi)
        time.sleep(0.15)
        row["title"] = strip_html_markup(paper.get("title") or row.get("title", ""))
        candidates = list(iter_semanticscholar_candidate_urls(paper))
        if not candidates:
            status_notes.append("No non-ACM open-version candidates in Semantic Scholar")
    except Exception as exc:  # noqa: BLE001
        candidates = []
        status_notes.append(f"Semantic Scholar lookup failed: {exc}")

    for candidate in candidates:
        try:
            pdf_bytes, final_url = resolve_to_pdf_bytes(candidate)
            if not pdf_bytes:
                continue
            output_path = Path(row["output_path"])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(pdf_bytes)
            row["status"] = "downloaded"
            row["pdf_url"] = final_url or candidate
            row["note"] = f"Recovered from open version: {final_url or candidate}"
            return manifest_path, index, row
        except Exception as exc:  # noqa: BLE001
            candidate_failures.append(f"{candidate} -> {exc}")

    if candidate_failures:
        row["note"] = candidate_failures[-1]
    elif status_notes:
        row["note"] = "; ".join(status_notes)
    else:
        row["note"] = "All open-version candidates failed"
    return manifest_path, index, row


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recover unresolved manifest rows from public open-access sources.")
    parser.add_argument("--root", required=True, type=Path, help="Root directory containing conference folders.")
    parser.add_argument("--include", nargs="*", default=[], help="Optional conference filter.")
    parser.add_argument("--workers", type=int, default=2, help="Parallel recovery workers.")
    parser.add_argument("--max-tasks", type=int, default=0, help="Optional cap for dry runs.")
    parser.add_argument(
        "--unpaywall-email",
        default=os.environ.get("UNPAYWALL_EMAIL", ""),
        help="Optional email for Unpaywall open-access lookup. Can also use UNPAYWALL_EMAIL.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest_rows = {path: load_manifest(path) for path in iter_manifest_paths(args.root, args.include)}
    tasks: list[tuple[Path, int, dict, str]] = []
    for manifest_path, rows in manifest_rows.items():
        for index, row in enumerate(rows):
            if row.get("status") in RECOVERABLE_STATUSES and row.get("doi", "").strip():
                tasks.append((manifest_path, index, row.copy(), args.unpaywall_email.strip()))

    if args.max_tasks > 0:
        tasks = tasks[: args.max_tasks]

    print(f"open-version recovery targets: {len(tasks)}", flush=True)

    recovered = 0
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(recover_row, task): task for task in tasks}
        for completed, future in enumerate(as_completed(futures), start=1):
            manifest_path, index, updated_row = future.result()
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
    print(f"recovered via open versions: {recovered}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
