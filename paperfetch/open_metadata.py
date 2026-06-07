from __future__ import annotations

from typing import Iterable
from urllib.parse import urlparse

import requests

from paperfetch.net import REQUEST_TIMEOUT


OPENALEX_HEADERS = {"User-Agent": "open-conference-paper-fetcher/0.1 (mailto:noreply@example.com)"}
SEMANTIC_SCHOLAR_HEADERS = {"User-Agent": "Mozilla/5.0"}
UNPAYWALL_HEADERS = {"User-Agent": "open-conference-paper-fetcher/0.1"}


def fetch_openalex_work(doi: str) -> dict:
    response = requests.get(
        f"https://api.openalex.org/works/https://doi.org/{doi}",
        headers=OPENALEX_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def fetch_semanticscholar_paper(doi: str) -> dict:
    response = requests.get(
        f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}",
        params={"fields": "title,openAccessPdf,externalIds,isOpenAccess"},
        headers=SEMANTIC_SCHOLAR_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def fetch_unpaywall_work(doi: str, email: str) -> dict:
    response = requests.get(
        f"https://api.unpaywall.org/v2/{doi}",
        params={"email": email},
        headers=UNPAYWALL_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def candidate_priority(url: str) -> tuple[int, str]:
    domain = urlparse(url).netloc.lower()
    if domain.startswith("www."):
        domain = domain[4:]
    preferred = {
        "arxiv.org": 0,
        "vtechworks.lib.vt.edu": 1,
        "repository.cam.ac.uk": 1,
        "api.repository.cam.ac.uk": 1,
        "orbi.uliege.be": 1,
        "uu.diva-portal.org": 1,
        "eprints.whiterose.ac.uk": 1,
        "repository.ubn.ru.nl": 1,
        "iris.uniroma1.it": 1,
        "openresearch-repository.anu.edu.au": 1,
        "repository.kaust.edu.sa": 1,
        "ntnuopen.ntnu.no": 1,
        "inria.hal.science": 2,
        "dspace.mit.edu": 3,
        "escholarship.org": 4,
        "zenodo.org": 5,
    }
    return preferred.get(domain, 2), url


def iter_candidate_urls(work: dict) -> Iterable[str]:
    direct_urls: list[str] = []
    landing_urls: list[str] = []
    seen: set[str] = set()

    for location in work.get("locations", []) or []:
        pdf_url = location.get("pdf_url")
        if pdf_url and "dl.acm.org" not in pdf_url:
            if pdf_url not in seen:
                seen.add(pdf_url)
                direct_urls.append(pdf_url)

        landing = location.get("landing_page_url")
        if (
            location.get("is_oa")
            and landing
            and "doi.org" not in landing
            and "dl.acm.org" not in landing
            and landing not in seen
        ):
            seen.add(landing)
            landing_urls.append(landing)

    direct_urls.sort(key=candidate_priority)
    landing_urls.sort(key=candidate_priority)
    for url in direct_urls:
        yield url
    if not direct_urls:
        for url in landing_urls:
            yield url


def iter_semanticscholar_candidate_urls(paper: dict) -> Iterable[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    pdf_url = ((paper.get("openAccessPdf") or {}).get("url") or "").strip()
    if pdf_url and "dl.acm.org" not in pdf_url:
        seen.add(pdf_url)
        candidates.append(pdf_url)

    arxiv_id = (((paper.get("externalIds") or {}).get("ArXiv")) or "").strip()
    if arxiv_id:
        arxiv_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
        if arxiv_url not in seen:
            seen.add(arxiv_url)
            candidates.append(arxiv_url)

    candidates.sort(key=candidate_priority)
    for url in candidates:
        yield url


def iter_unpaywall_candidate_urls(work: dict) -> Iterable[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    locations = []
    best_location = work.get("best_oa_location")
    if best_location:
        locations.append(best_location)
    locations.extend(work.get("oa_locations") or [])

    for location in locations:
        for key in ("url_for_pdf", "url", "url_for_landing_page"):
            url = (location.get(key) or "").strip()
            if not url or url in seen:
                continue
            if "dl.acm.org" in url or "doi.org" in url:
                continue
            seen.add(url)
            candidates.append(url)

    candidates.sort(key=candidate_priority)
    for url in candidates:
        yield url
