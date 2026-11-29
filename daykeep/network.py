"""Small, bounded HTTP client for user supplied public URLs.

DNS results are validated and the connection is pinned to one validated address.
TLS still verifies the original hostname. Redirects are revalidated. No proxy,
ambient credentials, cookies or private-network access are used.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit


class FetchError(ValueError):
    pass


@dataclass
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes


def public_target(url: str) -> tuple[str, str, int, str]:
    if not isinstance(url, str) or len(url) > 4096 or any(ord(c) < 32 for c in url):
        raise FetchError("Enter a valid public HTTP or HTTPS URL.")
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError
        host = parts.hostname.encode("idna").decode("ascii").rstrip(".")
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except (ValueError, UnicodeError):
        raise FetchError("Use a public HTTP or HTTPS URL without embedded credentials.") from None
    if port not in {80, 443}:
        raise FetchError("Public website checks support ports 80 and 443 only.")
    if host.lower() == "localhost" or host.lower().endswith((".localhost", ".local", ".internal")):
        raise FetchError("Local and private network addresses are not allowed.")
    addresses = resolve_public_host(host, port)
    path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
    return parts.scheme, host, port, addresses[0]


def resolve_public_host(host: str, port: int) -> list[str]:
    """Resolve once, rejecting the whole answer if any address is non-public."""
    if host.lower().rstrip(".") == "localhost" or host.lower().rstrip(".").endswith((".localhost", ".local", ".internal")):
        raise FetchError("Local and private network addresses are not allowed.")
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = sorted({entry[4][0].split("%")[0] for entry in results})
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise FetchError("Local and private network addresses are not allowed.")
    except (socket.gaierror, ValueError):
        raise FetchError("The public website address could not be resolved.") from None
    return addresses


def safe_request(url: str, *, method: str = "GET", body: bytes | None = None,
                 headers: dict[str, str] | None = None, max_bytes: int = 2_000_000,
                 timeout: float = 12.0, redirects: int = 4) -> Response:
    """Fetch a public page or send an explicitly configured notification.

    Only GET redirects are followed: authorization headers cannot cross origins.
    """
    current = url
    started = time.monotonic()
    for hop in range(redirects + 1):
        scheme, host, port, address = public_target(current)
        remaining = timeout * 2 - (time.monotonic() - started)
        if remaining <= 0:
            raise FetchError("The website took too long to respond.")
        connect_timeout = min(timeout, remaining)
        connection = (http.client.HTTPSConnection(host, port, timeout=connect_timeout,
                      context=ssl.create_default_context()) if scheme == "https"
                      else http.client.HTTPConnection(host, port, timeout=connect_timeout))
        # http.client uses host for Host and HTTPS SNI. Only its socket dial target
        # is replaced, closing the DNS-rebinding interval between validation/dial.
        def dial(_target, timeout=connect_timeout, source_address=None, **kwargs):
            return socket.create_connection((address, port), timeout, source_address)
        connection._create_connection = dial
        parts = urlsplit(current)
        target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        request_headers = {"User-Agent": "Daykeep/0.1 (+personal website monitor)",
                           "Accept": "text/html,application/xhtml+xml,application/rss+xml,application/atom+xml,text/plain;q=0.9,*/*;q=0.1",
                           "Accept-Encoding": "identity", "Connection": "close"}
        request_headers.update(headers or {})
        try:
            connection.request(method, target, body=body, headers=request_headers)
            response = connection.getresponse()
            response_headers = {k.lower(): v for k, v in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308}:
                if method != "GET":
                    raise FetchError("Notification endpoint redirects are not supported; use its final HTTPS URL.")
                location = response_headers.get("location")
                if not location or hop >= redirects:
                    raise FetchError("The website redirected too many times.")
                current = urljoin(current, location)
                continue
            if response.status < 200 or response.status >= 300:
                raise FetchError(f"Website returned HTTP {response.status}; no matching alert was generated.")
            if response_headers.get("content-encoding", "identity").lower() not in {"identity", ""}:
                raise FetchError("The website ignored the request for an uncompressed response.")
            length = response_headers.get("content-length", "")
            if length.isdigit() and int(length) > max_bytes:
                raise FetchError("The website response is too large to check safely.")
            chunks = []
            total = 0
            while True:
                remaining = timeout * 2 - (time.monotonic() - started)
                if remaining <= 0:
                    raise FetchError("The website took too long to respond.")
                if connection.sock:
                    connection.sock.settimeout(min(timeout, remaining))
                chunk = response.read1(min(65536, max_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise FetchError("The website response is too large to check safely.")
                chunks.append(chunk)
            return Response(current, response.status, response_headers, b"".join(chunks))
        except FetchError:
            raise
        except (OSError, http.client.HTTPException, UnicodeError, ValueError):
            raise FetchError("The website could not be reached securely. Check the address and try again.") from None
        finally:
            connection.close()
    raise FetchError("The website redirected too many times.")
