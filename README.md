# industry-research-kit

A claim-verification pipeline for industry research. A number is not trusted because it appears in an article. It goes into a ledger, gets checked against the **primary filing** wherever one exists, has every cited page **re-read to confirm it actually states the number**, and receives a verdict that can be traced back to what was fetched, when, and why.

Built for data-center / AI-compute research (neoclouds, power, capacity), where secondary write-ups routinely copy each other, round aggressively, and mix up periods.

## What it catches (real examples from `claims/neocloud_2026q4.yaml`, 2026-12-02)

| Problem | Example found |
|---|---|
| **Stale period** | CoreWeave Q2-2026 revenue ($2.575B) and backlog ($103.7B) were right, but the Q3 10-Q (filed 2026-11-12) already showed **$3.661B** and **$132.3B**. Marked `OUTDATED` with the newer value. |
| **YTD vs quarter** | Capex in a 10-Q cash-flow statement is year-to-date. The tool derives Q2 = $14.117B − $7.695B = **$6.422B** and Q3 = **$9.441B**, then recomputes capex/revenue (2.49× → 2.58×). |
| **Number not in the cited source** | "Crusoe 4.9 GW": none of the cited pages state it. One cited page instead says "1 GW operational, over 6 GW" (and elsewhere 12 GW). Marked `CONTESTED`, with the figures shown side by side and never averaged. |
| **One blog as the only support** | "Taiwan AI data centers up to 4.1 GW by 2035": checked against 7 pages, and only one C-tier blog states it. Better sources say MOEA expects about **1 GW by 2030** (DCD). |
| **Mixed metrics** | Nebius Q2 $582.3M is *total revenues*; the Q3 $973.8M often quoted next to it is the *AI-cloud segment*. Like-for-like Q3 total is **$980.8M**. Claims now require the metric name next to the number. |
| **Ambiguous definitions** | "64% of power requests approved" holds **by capacity** (3,033 / 4,758 MW = 63.7%, per The Reporter). **By case count** it is 40 / 79 = **50.6%**. |
| **Sources disagree on a fact** | Taipower's >5 MW freeze north of Taoyuan: DCD says August 2023, Taipei Times says September 2023. |

## Verdicts

`VERIFIED` (primary matches) · `OUTDATED` (right for its period, newer data exists) · `CORRECTED` (primary contradicts) · `CORROBORATED` (≥2 independent domains) · `SINGLE_SOURCE` · `CONTESTED` (a rival figure is confirmed) · `MISQUOTED` (cited page lacks the number) · `UNVERIFIABLE`

Rules: primary filings settle numbers. Support counts **once per registrable domain**, so syndicated copies are not independent. A page supports a number only if the number appears **near the topic words**, with English and Chinese units parsed (`$2.58 billion`, `25.8 億美元`, `100 megawatts`, `7.1%`). Sources are tiered A (filings, government, company IR) / B (established media, research firms) / C (blogs, vendors, directories).

## Open-source building blocks (stars checked via GitHub API, 2026-12-02)

| Tool | ★ | Used for |
|---|---|---|
| [edgartools](https://github.com/dgunning/edgartools) | 2.9K | SEC filings and XBRL facts (10-Q/10-K numbers; 6-K exhibit text for foreign filers) |
| [trafilatura](https://github.com/adbar/trafilatura) | 7.3K | Article-body extraction from cited pages |
| [ddgs](https://github.com/deedy5/ddgs) | 3.1K | Searching for further, independent sources |
| [DuckDB](https://github.com/duckdb/duckdb) | 43.6K | Append-only ledger of runs, evidence and verdicts; status-change diff between runs |
| [Pydantic](https://github.com/pydantic/pydantic) | 29.8K | Claim / evidence / verdict schemas (caught a bad date in the claims file) |
| [requests-cache](https://github.com/requests-cache/requests-cache) | 1.5K | On-disk HTTP cache: reproducible re-runs, polite to sites |
| [tenacity](https://github.com/jd/tenacity) | 8.8K | Retries with exponential backoff |
| [Jinja](https://github.com/pallets/jinja) | 11.8K | Verification report rendering |
| [pytest](https://github.com/pytest-dev/pytest) | 14.8K | 20 offline tests (number parsing, YTD→quarter, every verdict rule) |

Candidates evaluated but not wired in yet: [Docling](https://github.com/docling-project/docling) (71K, for PDF industry reports), [Crawl4AI](https://github.com/unclecode/crawl4ai) (88K, for JavaScript-rendered pages such as nebius.com that trafilatura cannot read), [OpenBB](https://github.com/OpenBB-finance/OpenBB) (76K, market data), [fredapi](https://github.com/mortada/fredapi) (1.7K, macro series).

## Run

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m irk claims/neocloud_2026q4.yaml      # writes reports/verification_latest.html
```

SEC requests use a generic identity; set `IRK_SEC_IDENTITY="name contact"` to use your own.

## License and third-party software

MIT-licensed (see `LICENSE`). No third-party code is bundled: pip installs the dependencies from `requirements.txt`, and each keeps its own license. The direct dependencies are edgartools (MIT), trafilatura (Apache-2.0), ddgs (MIT), DuckDB (MIT), Pydantic (MIT), requests-cache (BSD-2-Clause), tenacity (Apache-2.0), Jinja2 (BSD-3-Clause), PyYAML (MIT) and pytest (MIT). A scan of all 72 installed packages found no GPL or AGPL licenses.

Data: SEC EDGAR filings are public. Cited pages are fetched only to check whether they state a figure. Their contents stay in the git-ignored local cache and are never redistributed; reports contain only URLs, figures and verdicts. Sites that block automated access are recorded as "could not fetch", and no attempt is made to get around the block.

## Layout

```
irk/models.py         claim, evidence, verdict schemas
irk/numbers.py        multi-unit, bilingual number extraction + "number near topic" check
irk/sources/sec.py    XBRL facts, YTD→quarter derivation, newest-period detection, 6-K exhibit search
irk/sources/web.py    cached fetch + article extraction + source tiering
irk/sources/search.py further-source discovery
irk/verify.py         the verdict rules
irk/ledger.py         DuckDB ledger
irk/report.py         HTML report
claims/*.yaml         what is being checked, and where each number came from
```
