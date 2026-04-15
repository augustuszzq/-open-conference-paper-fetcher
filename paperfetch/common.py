from __future__ import annotations

import csv
import html
import re
from pathlib import Path
from typing import Iterable


MANIFEST_FIELDNAMES = [
    "conference",
    "year",
    "title",
    "status",
    "note",
    "doi",
    "landing_url",
    "pdf_url",
    "output_path",
]


def normalize_whitespace(text: str) -> str:
    return " ".join(text.split()).strip()


def strip_html_markup(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return normalize_whitespace(text)


def sanitize_filename(name: str, max_length: int = 140) -> str:
    cleaned = normalize_whitespace(strip_html_markup(name))
    cleaned = cleaned.replace("/", "-")
    cleaned = re.sub(r"[^A-Za-z0-9 _.,:;!()+\-\[\]{}']", "", cleaned)
    cleaned = cleaned.strip(" .")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    return cleaned or "untitled"


def build_output_path(root: Path, conference: str, year: str | int, title: str) -> Path:
    year_dir = root / conference / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)
    return year_dir / f"{sanitize_filename(title)}.pdf"


def load_manifest(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_manifest(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def iter_manifest_paths(root: Path, include: Iterable[str] | None = None) -> list[Path]:
    include_set = {item.upper() for item in include or []}
    manifests: list[Path] = []
    for conference_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        conference = conference_dir.name.upper()
        if include_set and conference not in include_set:
            continue
        manifests.extend(
            sorted(path for path in conference_dir.glob("*/manifest.csv") if path.is_file())
        )
    return manifests


def regenerate_summary(root: Path) -> None:
    lines: list[str] = []
    for conference_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        for year_dir in sorted(path for path in conference_dir.iterdir() if path.is_dir()):
            manifest_path = year_dir / "manifest.csv"
            if not manifest_path.exists():
                continue
            rows = load_manifest(manifest_path)
            counts: dict[str, int] = {}
            for row in rows:
                status = row.get("status", "")
                counts[status] = counts.get(status, 0) + 1
            summary = ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
            lines.append(f"{conference_dir.name} {year_dir.name}: {summary}")
    (root / "download_summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
