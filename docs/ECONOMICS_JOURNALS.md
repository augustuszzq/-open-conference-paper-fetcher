# Economics Journal Workflow

This workflow bootstraps manifests for the configured economics, finance, accounting, and statistics journals, then recovers only public/open PDFs.

It is designed for a user or their own Codex agent to run locally. This repo does not automate publisher login, institutional proxy access, cookies, CAPTCHA, or paywall bypasses.

## Setup

```bash
git clone https://github.com/augustuszzq/-open-conference-paper-fetcher.git
cd -open-conference-paper-fetcher
git checkout feature/econ-journals

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Check The Configured Journal List

```bash
python3 scripts/bootstrap_econ_journals.py --list-journals
```

Expected count:

```bash
python3 scripts/bootstrap_econ_journals.py --list-journals | wc -l
# 140
```

The journal configuration lives in `paperfetch/econ_journals.py`. It includes TOP, A+, A, A-, and B tiers.

## Bootstrap Metadata Manifests

This step queries Crossref and writes `manifest.csv` files. It does not download publisher PDFs.

```bash
python3 scripts/bootstrap_econ_journals.py \
  --root ./econ-papers \
  --from-year 2020 \
  --until-year 2025 \
  --mailto you@example.com
```

Output layout:

```text
econ-papers/
  AMERICAN_ECONOMIC_REVIEW/
    2025/
      manifest.csv
  ECONOMETRICA/
    2025/
      manifest.csv
  download_summary.txt
```

The historical `conference` manifest column stores a stable journal code such as `AMERICAN_ECONOMIC_REVIEW`.

## Run A Small Smoke Test

```bash
rm -rf /tmp/econ-paper-smoke
python3 scripts/bootstrap_econ_journals.py \
  --root /tmp/econ-paper-smoke \
  --from-year 2025 \
  --until-year 2025 \
  --journal "American Economic Review" \
  --rows-per-query 5

sed -n '1,3p' /tmp/econ-paper-smoke/AMERICAN_ECONOMIC_REVIEW/2025/manifest.csv
```

## Recover Open PDFs

Unpaywall does not require an API key, but it expects a contact email. OpenAlex and Semantic Scholar are also used.

```bash
UNPAYWALL_EMAIL=you@example.com \
python3 scripts/recover_open_versions.py \
  --root ./econ-papers \
  --workers 2
```

For a subset:

```bash
UNPAYWALL_EMAIL=you@example.com \
python3 scripts/recover_open_versions.py \
  --root ./econ-papers \
  --include AMERICAN_ECONOMIC_REVIEW ECONOMETRICA \
  --workers 2
```

Then optionally try arXiv title/author matching:

```bash
python3 scripts/recover_arxiv_titles.py \
  --root ./econ-papers \
  --include AMERICAN_ECONOMIC_REVIEW ECONOMETRICA
```

## Useful Filters

Bootstrap only TOP and A+ journals:

```bash
python3 scripts/bootstrap_econ_journals.py \
  --root ./econ-papers \
  --from-year 2020 \
  --until-year 2025 \
  --tier TOP A+ \
  --mailto you@example.com
```

Bootstrap selected journals:

```bash
python3 scripts/bootstrap_econ_journals.py \
  --root ./econ-papers \
  --from-year 2023 \
  --until-year 2025 \
  --journal "American Economic Review" "Econometrica" "Journal of Finance" \
  --mailto you@example.com
```

## Access Boundary

Many listed journals are hosted by AEA, OUP, Wiley, Elsevier, Springer, Chicago, Cambridge, Taylor & Francis, and other paywalled publishers.

This project intentionally does not:

- automate publisher login
- replay browser cookies
- use institutional proxy credentials
- solve CAPTCHA or anti-bot challenges
- fetch paywalled PDFs directly

The intended pattern is:

1. Use Crossref to build DOI/title/landing-page manifests.
2. Recover PDFs only from public open-access locations.
3. Leave unrecovered rows as `pending`, `error`, or `skipped` with notes.
4. If the user has legitimate access, they can manually add PDFs to the manifest `output_path` locations or extend the repo with source-specific, terms-compliant logic.

## Suggested Prompt For Another Codex

```text
Use the economics journal workflow in docs/ECONOMICS_JOURNALS.md.
Bootstrap manifests for 2020-2025 into ./econ-papers, then recover only public/open PDFs.
Do not automate publisher login, cookies, CAPTCHA, institutional proxy access, or paywall bypasses.
Use UNPAYWALL_EMAIL if I provide one.
After running, summarize download_summary.txt and list journals with remaining pending/error rows.
```
