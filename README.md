# Open Conference Paper Fetcher

Small CLI utilities for organizing conference papers by `conference/year`, downloading from openly accessible sources, and recovering missing PDFs from public repositories.

This repository intentionally focuses on public-access workflows:
- USENIX conference pages
- MLSys proceedings
- Crossref metadata
- OpenAlex
- Unpaywall
- Semantic Scholar
- arXiv

It does **not** include any direct paywalled publisher PDF fetcher, browser-login automation, CAPTCHA solving, cookie replay, or any logic intended to bypass site protections.

## What It Does

- Bootstrap and download openly accessible conference papers for:
  - `OSDI`
  - `NSDI`
  - `MLSys`
- Bootstrap `manifest.csv` files from Crossref metadata for other conferences.
- Bootstrap `manifest.csv` files for economics and finance journals by tier.
- Recover missing papers in existing manifests from:
  - OpenAlex-linked public PDFs
  - Unpaywall open-access locations
  - Semantic Scholar open-access links
  - arXiv title/author matching
- Maintain per-directory `manifest.csv` files and a root-level `download_summary.txt`.

## Repository Layout

- `scripts/fetch_public_conferences.py`
  Downloads public papers from USENIX and MLSys.
- `scripts/bootstrap_crossref_manifest.py`
  Creates a `manifest.csv` from Crossref metadata only.
- `scripts/bootstrap_econ_journals.py`
  Creates manifests for configured economics and finance journals from Crossref metadata.
- `scripts/recover_open_versions.py`
  Recovers unresolved manifest rows from public open-access sources.
- `scripts/recover_arxiv_titles.py`
  Recovers unresolved manifest rows by matching title and authors on arXiv.
- `paperfetch/`
  Shared helpers.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Quick Start

Download public OSDI, NSDI, and MLSys papers into `./papers`:

```bash
python3 scripts/fetch_public_conferences.py --root ./papers
```

Create a manifest from Crossref metadata:

```bash
python3 scripts/bootstrap_crossref_manifest.py \
  --root ./papers \
  --conference ASPLOS \
  --year 2026 \
  --container-title "Proceedings of the 31st ACM International Conference on Architectural Support for Programming Languages and Operating Systems" \
  --from-date 2025-01-01 \
  --until-date 2026-12-31 \
  --match-mode prefix
```

List configured economics journals:

```bash
python3 scripts/bootstrap_econ_journals.py --list-journals
```

Bootstrap economics journal manifests for a year range:

```bash
python3 scripts/bootstrap_econ_journals.py \
  --root ./papers \
  --from-year 2023 \
  --until-year 2025
```

Bootstrap only selected tiers or journals:

```bash
python3 scripts/bootstrap_econ_journals.py \
  --root ./papers \
  --from-year 2024 \
  --until-year 2025 \
  --tier TOP A+ \
  --journal "American Economic Review" "Econometrica"
```

Recover missing PDFs from public open-access links:

```bash
python3 scripts/recover_open_versions.py --root ./papers --include ASPLOS SOSP
```

Recover economics journal PDFs from public open-access links:

```bash
UNPAYWALL_EMAIL=you@example.com \
python3 scripts/recover_open_versions.py \
  --root ./papers \
  --include AMERICAN_ECONOMIC_REVIEW ECONOMETRICA
```

Recover missing PDFs from arXiv title/author matches:

```bash
python3 scripts/recover_arxiv_titles.py --root ./papers --include ASPLOS SOSP
```

## Manifest Format

Each `manifest.csv` uses these columns:

- `conference`
- `year`
- `title`
- `status`
- `note`
- `doi`
- `landing_url`
- `pdf_url`
- `output_path`

For journal workflows, the historical `conference` column stores a stable journal code such as `AMERICAN_ECONOMIC_REVIEW`. Files are organized as `journal_code/year/manifest.csv`.

## Economics Journal Coverage

`scripts/bootstrap_econ_journals.py` includes the configured TOP, A+, A, A-, and B economics/finance/accounting/statistics journals in `paperfetch/econ_journals.py`. Use `--list-journals` to inspect the exact titles and generated journal codes.

For a complete runbook that another Codex agent can follow, see `docs/ECONOMICS_JOURNALS.md`.

## Usage Notes

- Respect each provider's terms of service and rate limits.
- arXiv requests are intentionally rate-limited.
- Crossref requests should include a polite `User-Agent`.
- Unpaywall does not require an API key, but it expects a contact email through `--unpaywall-email` or `UNPAYWALL_EMAIL`.
- Public-recovery scripts only attempt non-ACM URLs.
- Many economics journals are hosted by paywalled publishers. This project records their DOI/landing pages in manifests and then attempts only open-access recovery paths.

## What Is Deliberately Not Included

- Any direct `dl.acm.org` PDF automation
- Any direct paywalled publisher PDF automation
- Any browser-login, institutional proxy, cookie, or CAPTCHA automation
- Any CAPTCHA or anti-bot circumvention
- Downloaded paper PDFs
- Local run logs or machine-specific manifests

## License

MIT
