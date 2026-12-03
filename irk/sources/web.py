"""Fetch a cited page and check that it really says what we cite.

requests-cache keeps every response on disk (reproducible re-runs, polite to sites),
tenacity retries transient failures, trafilatura extracts the article body.
"""
from __future__ import annotations

from urllib.parse import urlparse

import requests_cache
import trafilatura
from tenacity import retry, stop_after_attempt, wait_exponential

_session = requests_cache.CachedSession(".cache/http", expire_after=7 * 86400)
_session.headers["User-Agent"] = "industry-research-kit/0.1 (+research tool)"

TIER_A_SUFFIX = (".gov", ".gov.tw", "sec.gov", ".go.jp", ".gov.sg", ".gov.au")
TIER_B = {"reuters.com", "bloomberg.com", "ft.com", "wsj.com", "cnbc.com", "taipeitimes.com",
          "focustaiwan.tw", "theregister.com", "tomshardware.com", "datacenterdynamics.com",
          "nvidianews.nvidia.com", "semianalysis.com", "w.media", "digitimes.com",
          "theinformation.com", "techcrunch.com", "nikkei.com", "asia.nikkei.com",
          "twreporter.org", "eco-business.com", "cna.com.tw", "forbes.com", "businesswire.com"}


def domain(url: str) -> str:
    host = urlparse(url).netloc.lower().split(":")[0]
    parts = host.split(".")
    # crude registrable domain: keep last 3 labels for 2-letter ccTLD second levels (com.tw, co.jp)
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in {"com", "co", "org", "gov", "net", "ac", "edu"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def tier(url: str, entity_domains: list[str]) -> str:
    host = urlparse(url).netloc.lower()
    if any(host.endswith(s) for s in TIER_A_SUFFIX) or any(host.endswith(d) for d in entity_domains):
        return "A"
    if domain(url) in TIER_B or host in TIER_B:
        return "B"
    return "C"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
def _get(url: str) -> str:
    r = _session.get(url, timeout=25)
    r.raise_for_status()
    return r.text


BLOCKED = {401, 403, 429, 451}


def fetch_text(url: str) -> str | None:
    """trafilatura first; Agent Reach only for pages it cannot parse (JavaScript sites, PDFs).

    A site that refuses automated access (401/403/429/451) is reported as not fetched: the
    request is not re-sent through another service to get around the refusal."""
    is_pdf = url.lower().split("?")[0].endswith(".pdf")
    if not is_pdf:
        try:
            text = trafilatura.extract(_get(url), include_tables=True, favor_recall=True)
            if text:
                return text
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status in BLOCKED:
                return None
    from . import reach
    return reach.read(url)
