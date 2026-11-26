import asyncio
import ipaddress
import re
import socket
from urllib.parse import urlsplit, urlunsplit

from app.errors import AnalysisError


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        raise AnalysisError("INVALID_URL", "Provide a valid website URL.", 400)
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
        if (
            parts.scheme not in {"http", "https"}
            or not host
            or parts.username is not None
            or parts.password is not None
        ):
            raise ValueError
        host = host.rstrip(".").encode("idna").decode().lower()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if (
                len(host) > 253
                or "." not in host
                and host != "localhost"
                or any(
                    not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in host.split(".")
                )
            ):
                raise ValueError from None
        if port not in {None, 80, 443}:
            raise AnalysisError("BLOCKED_URL", "Only ports 80 and 443 are allowed.", 400)
        authority = f"[{host}]" if ":" in host else host
        if port is not None:
            authority += f":{port}"
        return urlunsplit((parts.scheme, authority, parts.path or "", parts.query, ""))
    except (ValueError, UnicodeError):
        raise AnalysisError(
            "INVALID_URL",
            "Provide a valid HTTP(S) website URL without credentials.",
            400,
        ) from None


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return (
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not (isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None)
    )


async def validate_public_url(value: str) -> str:
    url = normalize_url(value)
    host = urlsplit(url).hostname
    if host == "localhost" or host.endswith(".localhost"):
        raise AnalysisError("BLOCKED_URL", "Private or internal destinations are blocked.", 400)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        try:
            records = await asyncio.wait_for(
                asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM),
                10,
            )
            addresses = {record[4][0] for record in records}
        except (OSError, TimeoutError):
            raise AnalysisError(
                "SITE_UNREACHABLE", "The website hostname could not be resolved."
            ) from None
    else:
        addresses = {str(literal)}
    if not addresses or any(not is_public_ip(ip) for ip in addresses):
        raise AnalysisError("BLOCKED_URL", "Private or internal destinations are blocked.", 400)
    return url
