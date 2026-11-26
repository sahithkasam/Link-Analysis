import pytest

from app.errors import AnalysisError
from app.utils.validators import normalize_url, validate_public_url


async def test_mixed_dns_answers_blocked(monkeypatch):
    import asyncio
    import socket

    async def resolve(*args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 0)),
        ]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", resolve)
    with pytest.raises(AnalysisError) as error:
        await validate_public_url("https://example.com")
    assert error.value.code == "BLOCKED_URL"


@pytest.mark.parametrize("url", ["example.com", " https://example.com "])
async def test_normalize(url):
    assert await validate_public_url(url) == "https://example.com"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://example.com",
        "https://user:pass@example.com",
        "not-a-url",
        "https://exa mple.com",
        "x" * 2049,
    ],
)
def test_invalid(url):
    with pytest.raises(AnalysisError) as error:
        normalize_url(url)
    assert error.value.code == "INVALID_URL"


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "127.0.0.1",
        "10.0.0.1",
        "192.168.1.1",
        "172.16.0.1",
        "169.254.169.254",
        "[::1]",
        "[::ffff:127.0.0.1]",
        "0.0.0.0",
        "100.64.0.1",
        "224.0.0.1",
        "example.com:8080",
    ],
)
async def test_private(host):
    with pytest.raises(AnalysisError) as error:
        await validate_public_url("http://" + host)
    assert error.value.code == "BLOCKED_URL"
