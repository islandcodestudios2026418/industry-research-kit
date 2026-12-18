# industry-research-kit

[![tests](https://github.com/islandcodestudios2026418/industry-research-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/islandcodestudios2026418/industry-research-kit/actions/workflows/tests.yml)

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
| [pytest](https://github.com/pytest-dev/pytest) | 14.8K | 26 offline tests (number parsing, YTD→quarter, TTM rejection, every verdict rule, journal scoring) |

| [OpenBB](https://github.com/OpenBB-finance/OpenBB) | 76K | SEC 13F holdings, Form 4 insider trades, Federal Reserve rates (repo moved to `openbq-org/OpenBB` in 2026-09; installed only from PyPI `openbb==5.0.0`) |
| [fredapi](https://github.com/mortada/fredapi) | 1.7K | FRED series plus first-release values (revision check) when `IRK_FRED_API_KEY` is set |
| [Agent Reach](https://github.com/Panniantong/Agent-Reach) | 117K | Fallback reader for JavaScript pages and PDFs (investor letters, institutional reports); X posts from official accounts as leads. Installed separately with `uv tool` (CLI, not a pip dependency) |

Candidates evaluated but not wired in yet: [Docling](https://github.com/docling-project/docling) (71K, for PDF industry reports), [Crawl4AI](https://github.com/unclecode/crawl4ai) (88K, for JavaScript-rendered pages such as nebius.com that trafilatura cannot read), [FinMind](https://github.com/FinMind/FinMind) (3.0K, Taiwan monthly revenue and exports), [gridstatus](https://github.com/gridstatus/gridstatus) (459 stars, below the 1K bar: ISO interconnection queues and load).

## Official sources

Claims can name an official series or filing as their primary source (see `claims/official_demo.yaml`):

```yaml
primary: {kind: series, provider: fred, series_id: PAYEMS, obs_date: 2026-09-01, scale: 1000}
primary: {kind: series, provider: bls, series_id: CES0000000001, obs_date: 2026-10-01, scale: 1000}
primary: {kind: series, provider: eia, series_id: ELEC.SALES.US-ALL.M, obs_date: 2026-08-01}
primary: {kind: sec_13f, ticker: '0001067983', cusip: '037833100', period_end: 2026-09-30, field: shares}
```

Series are read from the agency's own endpoint. Free keys, set as user environment variables in your own shell (`setx IRK_...`): `IRK_FRED_API_KEY` (adds the first-release revision check), `IRK_BLS_API_KEY` (v2 limits instead of 25 queries/day), `IRK_EIA_API_KEY` (required for EIA), `IRK_CENSUS_API_KEY` (imports by HS code and country), `IRK_DART_API_KEY` (Korean filings: SK hynix, Samsung). FRED and BLS work without a key. On Windows the tools read missing keys from the user environment, so an MCP client that starts the server with a minimal environment still works; `key_status` reports which keys are set, never their values.

Data-center construction comes from the Census private construction spreadsheet, which has a separate "Data center" column (the Census API only has the broad "Office" category); `provider: census` with `series_id: Data center` works in claims, the watchlist and the journal.

Raw data for analysis goes to `data/` (git-ignored), with a `.source.txt` next to each file:

```bash
.venv/Scripts/python -m irk.collect series fred PAYEMS
.venv/Scripts/python -m irk.collect holders 0001067983      # latest 13F of a big investor
.venv/Scripts/python -m irk.collect insiders CRWV           # Form 4 insider trades
.venv/Scripts/python -m irk.collect treasury
.venv/Scripts/python -m irk.collect read https://www.berkshirehathaway.com/letters/2024ltr.pdf
.venv/Scripts/python -m irk.collect x "from:BLS_gov payrolls"   # needs your X login in Agent Reach
```

An X post is a lead, never evidence: it points at a filing or release, which is then checked itself. Agent Reach's web reader sends the URL to Jina Reader (a third party), so only public URLs go through it.

## Watchlist and observation journal

`watchlists/ai_compute.yaml` maps the AI-compute supply chain by link and country (US hyperscalers, neoclouds, accelerators, memory, Taiwan foundry/ODM/PCB/cooling, power, prices). `python -m irk.collect watchlist watchlists/ai_compute.yaml` pulls the latest quarter (SEC XBRL companyfacts) or month (TWSE/TPEx revenue via [FinMind](https://github.com/FinMind/FinMind), 3.0K stars) for each item, with the YoY change. Items without an official API yet (Korea HBM makers, Japanese equipment makers, ASML, Census) are listed as gaps.

`observations/ai_compute.yaml` is a forecast journal: what was noticed, the hypothesis, the metric that settles it, and when. `python -m irk.observe observations/ai_compute.yaml` scores due entries HIT or MISS against official data and writes `reports/observations_latest.md` with the hit rate per tag. Quarterly values derived from year-to-date totals only use a pair exactly 3 months apart, so trailing-twelve-month figures (Amazon reports them) are not mistaken for year-to-date.

## MCP server

`python -m irk.mcp_server` exposes the kit as read-only MCP tools (stdio), built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (25K stars): official X accounts and their posts, X search, recent SEC 8-K/6-K filings with item codes, press-release exhibit text, quarterly XBRL values, Taiwan monthly revenue, FRED/BLS/EIA series, 13F holdings, page/PDF reading, the watchlist snapshot and the observation journal.

`registry/official_accounts.yaml` lists the X accounts treated as official. A handle is listed only if its X profile links to the organization's own domain, checked live with `agent-reach twitter profile`; the blue check is not used, since it can be bought. People's accounts are matched by name, follower count and bio, and marked as such. No mature X MCP server existed (the most-starred had 36 stars and needed account cookies or a paid API), so the X tools sit on Agent Reach.

Market tools tie prices back to the industry: `industry_market_view` sets each watchlist company's TTM revenue growth (SEC) against its price change and price/sales, so it shows where expectations run ahead of or behind reported growth. Short interest is FINRA's official file. Prices, option chains and analyst consensus come from Yahoo Finance via [yfinance](https://github.com/ranaroussi/yfinance) (26K stars), are labeled secondary, and are used for personal research only. TradingView data is not pulled automatically: its terms forbid it.

Install the package once (`.venv/Scripts/pip install -e . --no-deps`), then register the `irk-mcp` entry point in Claude Code, which works from any working directory:

```bash
claude mcp add -s user issachar -- C:/Users/<you>/industry-research-kit/.venv/Scripts/irk-mcp.exe
```

Stability notes: the X channel is the least stable (X pauses automated reading after errors), so successful results are cached in `data/x_cache/` and returned marked `stale` when a call fails. Yahoo rate-limits; empty tickers are retried individually and reported under `missing`. A page that refuses automated access (401/403/429/451, e.g. bls.gov pages) is reported as not fetched and is not re-sent through another service; use the agency's API instead.

## Run

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m irk claims/neocloud_2026q4.yaml      # writes reports/verification_latest.html
```

SEC requests use a generic identity; set `IRK_SEC_IDENTITY="name contact"` to use your own.

## License and third-party software

MIT-licensed (see `LICENSE`). No third-party code is bundled: pip installs the dependencies from `requirements.txt`, and each keeps its own license. The direct dependencies are edgartools (MIT), trafilatura (Apache-2.0), ddgs (MIT), DuckDB (MIT), Pydantic (MIT), requests-cache (BSD-2-Clause), tenacity (Apache-2.0), Jinja2 (BSD-3-Clause), PyYAML (MIT) and pytest (MIT). OpenBB (Apache-2.0) and fredapi (Apache-2.0) were added on 2026-12-03. A scan of all 244 installed packages found one GPL package: codespell (GPL-2.0), a spelling linter pulled in by `openbb-devtools`. The kit never imports it and nothing is redistributed. No AGPL licenses.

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
