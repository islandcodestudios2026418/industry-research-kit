# Data coverage map: AI compute / data-center industry

Status as of 2026-12-03. "Wired" means the kit can fetch it today, "Gap" means it can't yet.
The industry is read as a chain. Money flows downstream, physical limits push upstream, and each link has its own official record.

| Link | What decides it | Official / primary record | Status |
|---|---|---|---|
| **Demand: hyperscaler capex** | MSFT, GOOGL, AMZN, META, ORCL spend, the biggest single driver | 10-Q/10-K cash-flow capex, guidance in 8-K earnings releases | Wired: quarterly capex for all five in the watchlist (SEC companyfacts) |
| **Neocloud economics** | Revenue, backlog (RPO), capex, debt | 10-Q/10-K XBRL, 8-K credit agreements, 424B prospectuses | Revenue/RPO/capex wired; debt terms gap |
| **Chips & packaging** | NVDA/AMD/AVGO supply, TSMC CoWoS | NVDA 10-Q, TSMC monthly revenue (TWSE MOPS), TSMC 6-K | Wired: NVDA/AVGO/AMD/MRVL/MU (XBRL), TSMC/ASE/Alchip/GUC monthly revenue (FinMind). Korea HBM (SK hynix, Samsung): gap, OpenDART key |
| **Trade flows** | Server and GPU imports, Taiwan exports | Census USA Trade (HS 8471/8473/8542), Taiwan MOF export stats | Gap: Census API now requires a free key; Korea total exports via FRED wired |
| **Construction** | Data-center construction spending | Census Value of Construction Put in Place (data-center category) | Gap: Census API, free key |
| **Power: supply** | New generation, retirements | EIA-860M planned generators, EIA electricity sales/prices | Wired via EIA API (needs key) |
| **Power: grid access** | Interconnection queues, large-load deals | ISO queues (PJM, ERCOT, MISO), FERC dockets, PJM capacity auction results | Gap: gridstatus is below the 1K-star bar; FERC eLibrary has no API |
| **Prices** | Hosting and compute price trend | BLS PPI "data processing, hosting" (PCU518210518210) | Wired (BLS series) |
| **Labor** | Industry employment and wages | BLS CES/QCEW NAICS 518210 | Wired (BLS series) |
| **Rates & credit** | Cost of the debt that funds the buildout | Fed H.15 (wired), FINRA TRACE bond trades (OpenBB `finra`) | Rates wired; bond spreads gap |
| **Policy** | Export controls, permitting, tax credits | Federal Register (BIS rules), Congress bills (OpenBB `uscongress`), FERC orders | Congress reachable via OpenBB; Federal Register gap |
| **Smart money** | Who is buying/selling | 13F (wired), Form 4 (wired), 13D/13G, N-PORT fund holdings (OpenBB `sec`) | 13F + Form 4 wired; 13D/G, N-PORT gap |
| **Management's own words** | Guidance, tone, capacity plans | Earnings-call webcasts (Agent Reach YouTube transcripts), 8-K exhibits | Reachable; not parsed into claims |
| **Institutional research** | BlackRock, Goldman, IEA, LBNL reports | PDFs on the institutions' own domains | Readable via Agent Reach; tiered B, never primary |

## Limits

- None of this predicts the future. It shows the current state and the leading indicators: capex guidance, RPO, interconnection queues, construction spending, PPI. A forecast built on top of them is a scenario with ranges, and the kit should record every one as a claim, then check it against the data later.
- Official series get revised. With a FRED key the kit compares first release with the current value.
- X posts and institutional reports are leads and tier B. Filings and agency series settle numbers.
