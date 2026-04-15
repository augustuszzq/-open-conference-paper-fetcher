from __future__ import annotations

import re
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


REQUEST_TIMEOUT = 120
MAX_RETRIES = 3
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
FETCH_HEADERS = {"User-Agent": USER_AGENT}


def fetch_html(url: str) -> str:
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                headers=FETCH_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            response.raise_for_status()
            return response.text
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(attempt)
    raise RuntimeError(f"failed to fetch {url}: {last_error}") from last_error


def download_file(url: str, destination) -> None:
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with requests.get(
                url,
                headers=FETCH_HEADERS,
                timeout=REQUEST_TIMEOUT,
                stream=True,
                allow_redirects=True,
            ) as response:
                response.raise_for_status()
                temp_path = destination.with_suffix(destination.suffix + ".part")
                with temp_path.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 128):
                        if chunk:
                            handle.write(chunk)
                temp_path.replace(destination)
                return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(attempt)
    raise RuntimeError(f"failed to download {url}: {last_error}") from last_error


def is_pdf_response(response: requests.Response) -> bool:
    content_type = (response.headers.get("content-type") or "").lower()
    if "application/pdf" in content_type:
        return True
    return response.content[:4] == b"%PDF"


def extract_html_pdf_candidates(base_url: str, html_text: str) -> list[str]:
    soup = BeautifulSoup(html_text, "html.parser")
    candidates: list[str] = []

    for selector in (
        'meta[name="citation_pdf_url"]',
        'meta[name="wkhealth_pdf_url"]',
        'meta[property="og:pdf"]',
    ):
        for meta in soup.select(selector):
            content = meta.get("content")
            if content:
                candidates.append(urljoin(base_url, content))

    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "")
        href_lower = href.lower()
        if (
            ".pdf" in href_lower
            or "bitstream" in href_lower
            or "/download" in href_lower
            or "/document" in href_lower
            or "/files/" in href_lower
            or "/servlets/purl/" in href_lower
        ):
            candidates.append(urljoin(base_url, href))

    for match in re.findall(r"https://[^\s\"'<>]+", html_text):
        lower = match.lower()
        if (
            ".pdf" in lower
            or "bitstream" in lower
            or "/download" in lower
            or "/document" in lower
            or "/servlets/purl/" in lower
        ):
            candidates.append(match)

    parsed = urlparse(base_url)
    if parsed.netloc == "escholarship.org":
        item_id = parsed.path.rstrip("/").split("/")[-1]
        if item_id.startswith("qt"):
            candidates.append(f"https://escholarship.org/content/{item_id}/{item_id}.pdf")

    deduped: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if candidate not in seen and "dl.acm.org" not in candidate:
            seen.add(candidate)
            deduped.append(candidate)
    return deduped


def resolve_to_pdf_bytes(url: str, depth: int = 0) -> tuple[bytes | None, str | None]:
    if depth > 2:
        return None, None

    parsed = urlparse(url)
    if parsed.netloc.endswith("arxiv.org"):
        paper_id = parsed.path.split("/")[-1].removesuffix(".pdf")
        if parsed.path.startswith("/abs/") or parsed.path.startswith("/pdf/"):
            url = f"https://arxiv.org/pdf/{paper_id}.pdf"

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                headers=FETCH_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            if response.status_code >= 400:
                raise requests.HTTPError(f"{response.status_code} for {url}")

            if is_pdf_response(response):
                return response.content, response.url

            html_candidates = extract_html_pdf_candidates(response.url, response.text)
            for candidate in html_candidates:
                pdf_bytes, final_url = resolve_to_pdf_bytes(candidate, depth + 1)
                if pdf_bytes:
                    return pdf_bytes, final_url
            return None, None
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(attempt)

    raise RuntimeError(f"failed to resolve open version from {url}: {last_error}") from last_error
