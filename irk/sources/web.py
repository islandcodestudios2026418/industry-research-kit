"""Fetch a cited page and check that it really says what we cite.

requests-cache keeps every response on disk (reproducible re-runs, polite to sites),
tenacity retries transient failures, trafilatura extracts the article body.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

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


class UnsafeURL(ValueError):
    pass


def check_public_url(url: str) -> None:
    """Refuse anything but http(s) to a public address.

    read_url is an MCP tool: a model that has read a hostile page can be steered into
    calling it on http://169.254.169.254/ (cloud credentials), localhost admin ports
    or a LAN device. Every redirect hop is checked too."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeURL(f"only http(s) URLs with a host: {url!r}")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror as e:
        raise UnsafeURL(f"cannot resolve {p.hostname}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise UnsafeURL(f"{p.hostname} resolves to non-public address {ip}")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True,
       retry=lambda rs: not isinstance(rs.outcome.exception(), UnsafeURL) if rs.outcome.failed else False)
def _get(url: str) -> str:
    for _ in range(6):
        check_public_url(url)
        r = _session.get(url, timeout=25, allow_redirects=False)
        if r.is_redirect and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            continue
        r.raise_for_status()
        return r.text
    raise requests_cache.requests.TooManyRedirects(url)


BLOCKED = {401, 403, 429, 451}


def fetch_text(url: str) -> str | None:
    """trafilatura first; Agent Reach only for pages it cannot parse (JavaScript sites, PDFs).

    A site that refuses automated access (401/403/429/451) is reported as not fetched: the
    request is not re-sent through another service to get around the refusal."""
    try:
        check_public_url(url)
    except UnsafeURL:
        return None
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
