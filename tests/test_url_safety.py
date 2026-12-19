"""read_url must not reach internal addresses (SSRF via a prompt-injected model)."""
import pytest

from irk.sources import web

BAD = [
    "http://169.254.169.254/latest/meta-data/",
    "http://127.0.0.1:8080/",
    "http://[::1]/",
    "http://10.0.0.1/",
    "http://192.168.1.1/",
    "file:///etc/passwd",
    "-oProxyCommand=x",
    "ftp://example.com/",
]


@pytest.mark.parametrize("url", BAD)
def test_unsafe_urls_refused(url):
    with pytest.raises(web.UnsafeURL):
        web.check_public_url(url)


@pytest.mark.parametrize("url", BAD)
def test_fetch_text_returns_none(url):
    assert web.fetch_text(url) is None


def test_public_ip_literal_allowed():
    web.check_public_url("https://8.8.8.8/")
