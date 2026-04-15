#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperfetch.common import build_output_path, regenerate_summary, write_manifest
from paperfetch.net import download_file, fetch_html


USENIX_EVENTS = {
    "OSDI": {
        2023: "https://www.usenix.org/conference/osdi23/technical-sessions",
        2024: "https://www.usenix.org/conference/osdi24/technical-sessions",
        2025: "https://www.usenix.org/conference/osdi25/technical-sessions",
    },
    "NSDI": {
        2023: "https://www.usenix.org/conference/nsdi23/technical-sessions",
        2024: "https://www.usenix.org/conference/nsdi24/technical-sessions",
        2025: "https://www.usenix.org/conference/nsdi25/technical-sessions",
    },
}

MLSYS_YEARS = [2023, 2024, 2025]


@dataclass
class Paper:
    conference: str
    year: int
    source_type: str
    landing_url: str
    title: str = ""
    pdf_url: str | None = None
    status: str = "pending"
    note: str = ""
    doi: str = ""
    output_path: str = ""


def extract_title_from_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for meta_name in ("citation_title", "dc.Title"):
        meta = soup.find("meta", attrs={"name": meta_name})
        if meta and meta.get("content"):
            return meta["content"].strip()
    title_tag = soup.find("title")
    if title_tag:
        return title_tag.get_text(" ", strip=True).split("|")[0].strip()
    return ""


def unique_preserve_order(values):
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def discover_usenix(conferences: list[str], years: list[int]) -> list[Paper]:
    papers: list[Paper] = []
    for conference in conferences:
        if conference not in USENIX_EVENTS:
            continue
        for year, url in USENIX_EVENTS[conference].items():
            if year not in years:
                continue
            html = fetch_html(url)
            soup = BeautifulSoup(html, "html.parser")
            links = unique_preserve_order(
                urljoin("https://www.usenix.org", anchor["href"])
                for anchor in soup.select("a[href]")
                if f"/conference/{conference.lower()}{str(year)[-2:]}/presentation/" in anchor["href"]
            )
            papers.extend(
                Paper(conference=conference, year=year, source_type="usenix", landing_url=link)
                for link in links
            )
            print(f"discovered {conference} {year}: {len(links)} papers", flush=True)
    return papers


def discover_mlsys(years: list[int]) -> list[Paper]:
    papers: list[Paper] = []
    for year in years:
        if year not in MLSYS_YEARS:
            continue
        html = fetch_html(f"https://proceedings.mlsys.org/paper_files/paper/{year}")
        soup = BeautifulSoup(html, "html.parser")
        year_papers: list[Paper] = []
        for anchor in soup.select('a[title="paper title"]'):
            href = anchor.get("href", "")
            title = anchor.get_text(" ", strip=True)
            if not href or not title:
                continue
            year_papers.append(
                Paper(
                    conference="MLSys",
                    year=year,
                    source_type="mlsys",
                    landing_url=urljoin("https://proceedings.mlsys.org", href),
                    title=title,
                )
            )
        papers.extend(year_papers)
        print(f"discovered MLSys {year}: {len(year_papers)} papers", flush=True)
    return papers


def resolve_usenix_pdf(paper: Paper) -> tuple[str, str]:
    html = fetch_html(paper.landing_url)
    title = extract_title_from_html(html) or paper.title
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", attrs={"name": "citation_pdf_url"})
    if meta and meta.get("content"):
        return title, meta["content"]
    raise RuntimeError(f"no PDF found on {paper.landing_url}")


def resolve_mlsys_pdf(paper: Paper) -> tuple[str, str]:
    if "-Abstract-Conference.html" in paper.landing_url:
        pdf_url = paper.landing_url.replace("/hash/", "/file/").replace(
            "-Abstract-Conference.html", "-Paper-Conference.pdf"
        )
        return paper.title, pdf_url

    html = fetch_html(paper.landing_url)
    resolved_title = extract_title_from_html(html) or paper.title
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", attrs={"name": "citation_pdf_url"})
    if meta and meta.get("content"):
        return resolved_title, meta["content"]
    raise RuntimeError(f"no PDF found on {paper.landing_url}")


def download_paper(root: Path, paper: Paper) -> Paper:
    try:
        if paper.source_type == "usenix":
            paper.title, paper.pdf_url = resolve_usenix_pdf(paper)
        elif paper.source_type == "mlsys":
            paper.title, paper.pdf_url = resolve_mlsys_pdf(paper)
        else:
            raise RuntimeError(f"unsupported source type {paper.source_type}")

        destination = build_output_path(root, paper.conference, paper.year, paper.title)
        paper.output_path = str(destination)
        if destination.exists() and destination.stat().st_size > 0:
            paper.status = "exists"
            return paper
        download_file(paper.pdf_url, destination)
        paper.status = "downloaded"
        return paper
    except Exception as exc:  # noqa: BLE001
        paper.status = "error"
        paper.note = str(exc)
        if not paper.output_path and paper.title:
            paper.output_path = str(build_output_path(root, paper.conference, paper.year, paper.title))
        return paper


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download public OSDI/NSDI/MLSys papers.")
    parser.add_argument("--root", required=True, type=Path, help="Output root directory.")
    parser.add_argument(
        "--conferences",
        nargs="+",
        default=["OSDI", "NSDI", "MLSys"],
        choices=["OSDI", "NSDI", "MLSys"],
        help="Conferences to fetch.",
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=[2023, 2024, 2025],
        help="Conference years to fetch.",
    )
    parser.add_argument("--workers", type=int, default=4, help="Parallel download workers.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.root.mkdir(parents=True, exist_ok=True)

    all_papers: list[Paper] = []
    all_papers.extend(discover_usenix(args.conferences, args.years))
    if "MLSys" in args.conferences:
        all_papers.extend(discover_mlsys(args.years))

    print(f"total discovered papers: {len(all_papers)}", flush=True)

    completed: list[Paper] = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(download_paper, args.root, paper): paper for paper in all_papers}
        total = len(futures)
        for index, future in enumerate(as_completed(futures), start=1):
            paper = future.result()
            completed.append(paper)
            label = paper.title or paper.landing_url
            print(f"[{index}/{total}] {paper.conference} {paper.year} {paper.status}: {label}", flush=True)

    grouped: dict[tuple[str, int], list[dict]] = {}
    for paper in completed:
        grouped.setdefault((paper.conference, paper.year), []).append(
            {
                "conference": paper.conference,
                "year": str(paper.year),
                "title": paper.title,
                "status": paper.status,
                "note": paper.note,
                "doi": paper.doi,
                "landing_url": paper.landing_url,
                "pdf_url": paper.pdf_url or "",
                "output_path": paper.output_path,
            }
        )

    for (conference, year), rows in sorted(grouped.items()):
        write_manifest(args.root / conference / str(year) / "manifest.csv", rows)

    regenerate_summary(args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
