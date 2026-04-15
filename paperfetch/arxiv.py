from __future__ import annotations

import re
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from typing import Iterable

import requests

from paperfetch.common import strip_html_markup
from paperfetch.net import REQUEST_TIMEOUT


ARXIV_API_URL = "http://export.arxiv.org/api/query"
ARXIV_MIN_INTERVAL_SECONDS = 3.2
ARXIV_HEADERS = {"User-Agent": "open-conference-paper-fetcher/0.1 (mailto:noreply@example.com)"}
ARXIV_MAX_RESULTS = 10
GENERIC_TOKENS = {
    "accelerating",
    "acceleration",
    "analysis",
    "approach",
    "architectures",
    "architecture",
    "compiler",
    "computing",
    "data",
    "design",
    "dynamic",
    "efficient",
    "enabling",
    "evaluation",
    "framework",
    "high",
    "large",
    "learning",
    "machine",
    "management",
    "memory",
    "model",
    "models",
    "modern",
    "performance",
    "practical",
    "processing",
    "programming",
    "runtime",
    "scalable",
    "scale",
    "serverless",
    "serving",
    "storage",
    "support",
    "system",
    "systems",
    "toward",
    "towards",
    "using",
}
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "of",
    "on",
    "or",
    "the",
    "their",
    "through",
    "to",
    "via",
    "with",
}

ARXIV_LOCK = threading.Lock()
LAST_ARXIV_REQUEST = 0.0


def normalize_text(text: str) -> str:
    text = strip_html_markup(text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    replacements = {
        "λ": " lambda ",
        "μ": " micro ",
        "–": " ",
        "—": " ",
        "−": " ",
        "&": " and ",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def iter_significant_title_tokens(title: str) -> Iterable[tuple[int, str]]:
    normalized = normalize_text(title)
    seen: set[str] = set()
    for index, token in enumerate(normalized.split()):
        if token in STOPWORDS:
            continue
        if len(token) < 4 and not any(ch.isdigit() for ch in token):
            continue
        if token in seen:
            continue
        seen.add(token)
        yield index, token


def select_query_tokens(title: str) -> list[str]:
    tokens = list(iter_significant_title_tokens(title))
    if not tokens:
        return []

    scored: list[tuple[float, int, str]] = []
    total = len(tokens)
    for index, token in tokens:
        score = float(len(token))
        if any(ch.isdigit() for ch in token):
            score += 6.0
        if index == 0:
            score += 4.0
        elif index == 1:
            score += 2.0
        if index >= max(total - 2, 0):
            score += 1.5
        if token not in GENERIC_TOKENS:
            score += 2.0
        scored.append((score, index, token))

    picked = sorted(scored, key=lambda item: (-item[0], item[1]))[:3]
    picked.sort(key=lambda item: item[1])
    return [token for _, _, token in picked]


def build_arxiv_query(title: str) -> str:
    tokens = select_query_tokens(title)
    if not tokens:
        return ""
    return " AND ".join(f"ti:{token}" for token in tokens)


def parse_arxiv_entries(feed_xml: str) -> list[dict]:
    root = ET.fromstring(feed_xml)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries: list[dict] = []
    for entry in root.findall("a:entry", ns):
        title = entry.findtext("a:title", default="", namespaces=ns).strip()
        authors = [
            author.findtext("a:name", default="", namespaces=ns).strip()
            for author in entry.findall("a:author", ns)
        ]
        pdf_url = ""
        for link in entry.findall("a:link", ns):
            if link.attrib.get("title") == "pdf":
                pdf_url = link.attrib.get("href", "").strip()
                break
        entries.append({"title": title, "authors": authors, "pdf_url": pdf_url})
    return entries


def fetch_arxiv_entries(title: str) -> tuple[str, list[dict]]:
    global LAST_ARXIV_REQUEST

    query = build_arxiv_query(title)
    if not query:
        return "", []

    with ARXIV_LOCK:
        wait_seconds = LAST_ARXIV_REQUEST + ARXIV_MIN_INTERVAL_SECONDS - time.monotonic()
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        response = requests.get(
            ARXIV_API_URL,
            params={"search_query": query, "start": 0, "max_results": ARXIV_MAX_RESULTS},
            headers=ARXIV_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        LAST_ARXIV_REQUEST = time.monotonic()

    response.raise_for_status()
    return query, parse_arxiv_entries(response.text)


def author_surnames(authors: Iterable[str]) -> set[str]:
    surnames: set[str] = set()
    for author in authors:
        normalized = normalize_text(author)
        parts = normalized.split()
        if parts:
            surnames.add(parts[-1])
    return surnames


def score_arxiv_entry(target_title: str, target_authors: list[str], entry: dict) -> tuple[float, int, float]:
    target_normalized = normalize_text(target_title)
    entry_normalized = normalize_text(entry["title"])
    title_similarity = SequenceMatcher(None, target_normalized, entry_normalized).ratio()

    target_tokens = {token for _, token in iter_significant_title_tokens(target_title)}
    entry_tokens = {token for _, token in iter_significant_title_tokens(entry["title"])}
    token_overlap = len(target_tokens & entry_tokens) / max(1, len(target_tokens))

    overlap_count = len(author_surnames(target_authors) & author_surnames(entry["authors"]))
    score = title_similarity + token_overlap + min(overlap_count, 3) * 0.2
    return score, overlap_count, title_similarity


def pick_matching_arxiv_entry(title: str, authors: list[str], entries: list[dict]) -> tuple[dict | None, str]:
    if not entries:
        return None, "No arXiv entries matched query"

    ranked = sorted((score_arxiv_entry(title, authors, entry), entry) for entry in entries)
    best_metrics, best_entry = ranked[-1]
    score, overlap_count, title_similarity = best_metrics

    if authors:
        if overlap_count < 1:
            return None, "Best arXiv candidate had no author overlap"
        if title_similarity < 0.82:
            return None, f"Best arXiv candidate title similarity too low: {title_similarity:.3f}"
    elif title_similarity < 0.95:
        return None, f"Best arXiv candidate title similarity too low: {title_similarity:.3f}"

    if score < 1.55:
        return None, f"Best arXiv candidate combined score too low: {score:.3f}"

    return best_entry, ""
