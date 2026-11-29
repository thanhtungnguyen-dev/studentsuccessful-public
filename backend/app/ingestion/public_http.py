"""Bounded public GETs with DNS pinning; no proxy, cookies or credential forwarding."""

import http.client
import ipaddress
import queue
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit

import httpx

from backend.app.ingestion.robots_policy import (
    MAX_ROBOTS_BYTES,
    USER_AGENT,
    SourcePolicyCache,
    retry_after_seconds,
)
from backend.app.ingestion.source_permissions import assert_source_permitted

MAX_BYTES = 5 * 1024 * 1024
_DNS_SLOTS = threading.BoundedSemaphore(8)


def public_url(value: str) -> str:
    if len(value) > 1000 or any(ord(c) <= 32 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValueError("Unsafe public URL")
    p = urlsplit(value)
    if (
        p.scheme not in {"http", "https"}
        or not p.hostname
        or p.username is not None
        or p.password is not None
    ):
        raise ValueError("Unsafe public URL")
    host = p.hostname.lower().rstrip(".")
    if p.port not in {None, 80 if p.scheme == "http" else 443}:
        raise ValueError("Nonstandard port")
    if host in {"localhost", "metadata.google.internal"} or host.endswith(
        (".localhost", ".local", ".internal")
    ):
        raise ValueError("Private host")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise ValueError("Private address")
    return value


def public_addresses(host: str, port: int, timeout: float = 10) -> list[str]:
    # A stuck OS resolver cannot consume unbounded worker time or thread count.
    if not _DNS_SLOTS.acquire(blocking=False):
        raise httpx.ConnectTimeout("DNS capacity exhausted")
    result = queue.Queue(maxsize=1)

    def resolve():
        try:
            result.put(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
        except Exception as exc:
            result.put(exc)
        finally:
            _DNS_SLOTS.release()

    threading.Thread(target=resolve, daemon=True).start()
    try:
        answers = result.get(timeout=min(timeout, 10))
    except queue.Empty as exc:
        raise httpx.ConnectTimeout("DNS deadline exceeded") from exc
    if isinstance(answers, Exception):
        raise httpx.ConnectError("Public DNS resolution failed") from answers
    addresses = sorted({item[4][0] for item in answers})
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("DNS resolved to a nonpublic address")
    return addresses


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, TypeError):
        return ssl.create_default_context()

# One cache per worker process. Policy loads are single-flight per authority;
# cache size, TTL, response bytes and crawl waits are all bounded.
_SOURCE_POLICIES = SourcePolicyCache()


class _Usage:
    def __init__(self):
        self.events = []

    def start(self, method, url, role):
        p = urlsplit(url)
        # Never include tokens, tracking values or signed query strings in logs.
        event = {"method": method, "url": p._replace(query="", fragment="").geturl(),
                 "role": role, "body_bytes_received": 0}
        self.events.append(event)
        return event

    def snapshot(self):
        methods = {}
        for event in self.events:
            method = event["method"]
            methods[method] = methods.get(method, 0) + 1
        return {
            "requests": len(self.events),
            "response_body_bytes": sum(event["body_bytes_received"] for event in self.events),
            "methods": methods,
            "request_events": [dict(event) for event in self.events],
            "partial_body_bytes_unknown": any(event.get("partial_body_bytes_unknown") for event in self.events),
            "unknown_body_bytes_upper_bound": sum(event.get("unknown_body_bytes_upper_bound", 0) for event in self.events),
        }

    def annotate(self, error):
        error.ss_http_usage = self.snapshot()
        if self.events and self.events[-1].get("status", 0) >= 400:
            last = self.events[-1]
            if getattr(error, "status_code", None) is None:
                error.status_code = last["status"]
            if getattr(error, "retry_after_seconds", None) is None:
                error.retry_after_seconds = last.get("retry_after_seconds")
        return error


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise httpx.ReadTimeout("Public fetch deadline exceeded")
    return remaining


class _SocketDeadline:
    """Interrupt header reads even when a peer trickles bytes before each timeout."""

    def __init__(self, sock, deadline):
        self.expired = threading.Event()

        def interrupt():
            self.expired.set()
            try:
                # Invoke the base TCP operation: SSLSocket.shutdown also
                # clears _sslobj, which must not race its active read thread.
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except OSError:
                pass

        self.timer = threading.Timer(_remaining(deadline), interrupt)
        self.timer.daemon = True
        self.timer.start()

    def cancel(self):
        self.timer.cancel()


def _read_body(response, sock, *, deadline, limit, event):
    if response.getheader("Content-Encoding", "identity").lower() not in {"identity", ""}:
        event["partial_body_bytes_unknown"] = True
        event["unknown_body_bytes_upper_bound"] = limit+1
        raise ValueError("Compressed responses are not accepted")
    length = response.getheader("Content-Length")
    declared_length = None
    if length:
        try:
            declared_length = int(length)
            if declared_length < 0:
                raise ValueError("Negative Content-Length")
        except ValueError:
            event["partial_body_bytes_unknown"] = True
            event["unknown_body_bytes_upper_bound"] = limit+1
            raise ValueError("Invalid Content-Length") from None
        if declared_length > limit:
            event["partial_body_bytes_unknown"] = True
            event["unknown_body_bytes_upper_bound"] = limit+1
            raise ValueError("Response too large")
    chunks, size = [], 0
    while True:
        sock.settimeout(_remaining(deadline))
        try:
            chunk = response.read1(min(65536, limit + 1 - size))
        except Exception as exc:
            # Returned chunks are measured exactly. An interrupted read1 may
            # have buffered additional bytes internally; reserve only the tail.
            partial = getattr(exc, "partial", None)
            if isinstance(partial, bytes):
                size += len(partial)
                event["body_bytes_received"] = size
            event["partial_body_bytes_unknown"] = True
            event["unknown_body_bytes_upper_bound"] = max(0, limit + 1 - size)
            raise
        if not chunk:
            if declared_length is not None and size < declared_length:
                raise ValueError("Incomplete response body")
            break
        size += len(chunk)
        event["body_bytes_received"] = size
        if size > limit:
            raise ValueError("Response too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _raw_get(url, *, deadline, headers=None, redirects=3, usage, role="CONTENT",
             limit=MAX_BYTES, enforce_policy=True):
    """Internal pinned primitive; only policy reads omit the recursive gate."""
    for hop in range(redirects + 1):
        public_url(url)
        assert_source_permitted(url)
        if enforce_policy:
            _SOURCE_POLICIES.require(url, lambda policy_url: _raw_get(
                policy_url, deadline=deadline, redirects=5, usage=usage,
                role="ROBOTS", limit=MAX_ROBOTS_BYTES, enforce_policy=False), deadline=deadline)
        p = urlsplit(url)
        port = p.port or (443 if p.scheme == "https" else 80)
        event = usage.start("GET", url, role)
        connection = None
        guard = None
        try:
            addresses = public_addresses(p.hostname, port, _remaining(deadline))
            # HTTPSConnection's default_port is 443. HTTPConnection over a TLS
            # socket emits Host: host:443, which can loop canonical redirects.
            connection_type = http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection
            connection = connection_type(p.hostname, port, timeout=min(_remaining(deadline), 10))
            sock = socket.create_connection((addresses[0], port), timeout=min(_remaining(deadline), 10))
            if p.scheme == "https":
                try:
                    sock.settimeout(_remaining(deadline))
                    sock = _ssl_context().wrap_socket(sock, server_hostname=p.hostname)
                except Exception:
                    sock.close()
                    raise
            sock.settimeout(_remaining(deadline))
            connection.sock = sock
            guard = _SocketDeadline(sock, deadline)
            request_headers = {"Accept": (headers or {}).get("Accept", "*/*"),
                               "Accept-Encoding": "identity", "User-Agent": USER_AGENT}
            if hop == 0:
                request_headers.update({k: v for k, v in (headers or {}).items()
                                        if k in {"If-None-Match", "If-Modified-Since"}})
            connection.request("GET", p.path + ("?" + p.query if p.query else "") or "/", headers=request_headers)
            response = connection.getresponse()
            event["status"] = response.status
            delay = retry_after_seconds(response.getheader("Retry-After"))
            if delay is not None:
                event["retry_after_seconds"] = delay
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                try:
                    if not location or hop == redirects:
                        raise ValueError("Redirect limit or missing destination")
                    destination = public_url(urljoin(url, location))
                    if p.scheme == "https" and urlsplit(destination).scheme != "https":
                        raise ValueError("HTTPS downgrade")
                except ValueError:
                    event["partial_body_bytes_unknown"] = True
                    event["unknown_body_bytes_upper_bound"] = min(limit, 65536)+1
                    raise
                # Read a small bounded redirect body so its actual bytes count;
                # validate the destination first, before even considering DNS.
                _read_body(response, sock, deadline=deadline, limit=min(limit, 65536), event=event)
                url = destination
                continue
            content = _read_body(response, sock, deadline=deadline, limit=limit, event=event)
            return httpx.Response(response.status, headers=dict(response.getheaders()),
                                  content=content, request=httpx.Request("GET", url))
        except TimeoutError as exc:
            event["error"] = "ReadTimeout"
            raise httpx.ReadTimeout("Public fetch timed out") from exc
        except (OSError, http.client.HTTPException) as exc:
            if guard is not None and guard.expired.is_set():
                event["error"] = "ReadTimeout"
                raise httpx.ReadTimeout("Public fetch deadline exceeded") from exc
            event["error"] = "RequestError"
            raise httpx.RequestError("Public fetch failed") from exc
        except Exception as exc:
            event["error"] = type(exc).__name__
            raise
        finally:
            if guard is not None:
                guard.cancel()
            if connection is not None:
                connection.close()
    raise ValueError("Redirect limit")


def public_get(url: str, *, timeout: float = 10, headers: dict | None = None,
               redirects: int = 3) -> httpx.Response:
    """Bounded public GET, enforcing robots and DNS pinning on every hop.

    Direct /robots.txt reads bootstrap and populate the same cache, which lets
    an explicitly metered operational caller avoid a second policy download.
    HTTP usage (including policy reads, redirects and failed reads) is attached
    to the response or exception rather than hidden inside an outer call count.
    """
    usage = _Usage()
    try:
        public_url(url)
        assert_source_permitted(url)
        if not 0 < timeout <= 120 or not 0 <= redirects <= 5:
            raise ValueError("Invalid public request limits")
        deadline = time.monotonic() + timeout
        parsed = urlsplit(url)
        policy_read = parsed.path == "/robots.txt" and not parsed.query and not parsed.fragment
        response = _raw_get(url, deadline=deadline, headers=headers, redirects=redirects,
                            usage=usage, enforce_policy=not policy_read,
                            role="ROBOTS" if policy_read else "CONTENT",
                            limit=MAX_ROBOTS_BYTES if policy_read else MAX_BYTES)
        if policy_read:
            _SOURCE_POLICIES.remember(url, response, deadline=deadline)
        response.extensions["ss_http_usage"] = usage.snapshot()
        return response
    except Exception as exc:
        usage.annotate(exc)
        raise


def public_workday_post_json(url: str, payload: dict, *, timeout: float = 10) -> httpx.Response:
    """One policy-checked public Workday CXS search; no arbitrary POSTs."""
    import json
    import re

    usage = _Usage()
    connection = None
    guard = None
    event = None
    try:
        p = urlsplit(public_url(url))
        assert_source_permitted(url)
        host = (p.hostname or "").lower()
        if (p.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+\.wd[0-9]+\.myworkdayjobs\.com", host)
                or not re.fullmatch(r"/wday/cxs/[A-Za-z0-9_-]{1,80}/[A-Za-z0-9_.-]{1,128}/jobs", p.path)
                or p.query or p.fragment or p.path.split("/")[3] != host.split(".")[0]
                or p.path.split("/")[4] in {".", ".."}):
            raise ValueError("Only canonical Workday public CXS jobs endpoints are permitted")
        if (set(payload) != {"appliedFacets", "limit", "offset", "searchText"}
                or payload["appliedFacets"] != {} or type(payload["limit"]) is not int
                or not 1 <= payload["limit"] <= 20 or type(payload["offset"]) is not int
                or not 0 <= payload["offset"] <= 2000 or not isinstance(payload["searchText"], str)
                or not re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9 -]{0,58}[A-Za-z0-9])?", payload["searchText"])):
            raise ValueError("Unexpected Workday search request")
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        if len(body) > 512:
            raise ValueError("Workday request too large")
        if not 0 < timeout <= 120:
            raise ValueError("Invalid public request limits")
        deadline = time.monotonic() + timeout
        _SOURCE_POLICIES.require(url, lambda policy_url: _raw_get(
            policy_url, deadline=deadline, redirects=5, usage=usage, role="ROBOTS",
            limit=MAX_ROBOTS_BYTES, enforce_policy=False), deadline=deadline)
        event = usage.start("POST", url, "CONTENT")
        addresses = public_addresses(host, 443, _remaining(deadline))
        connection = http.client.HTTPSConnection(host, 443, timeout=min(_remaining(deadline), 10))
        sock = socket.create_connection((addresses[0], 443), timeout=min(_remaining(deadline), 10))
        try:
            sock.settimeout(_remaining(deadline))
            sock = _ssl_context().wrap_socket(sock, server_hostname=host)
        except Exception:
            sock.close()
            raise
        sock.settimeout(_remaining(deadline))
        connection.sock = sock
        guard = _SocketDeadline(sock, deadline)
        connection.request("POST", p.path, body=body, headers={
            "Accept": "application/json", "Content-Type": "application/json",
            "Content-Length": str(len(body)), "Accept-Encoding": "identity", "User-Agent": USER_AGENT})
        response = connection.getresponse()
        event["status"] = response.status
        delay = retry_after_seconds(response.getheader("Retry-After"))
        if delay is not None:
            event["retry_after_seconds"] = delay
        if response.status in {301, 302, 303, 307, 308}:
            event["partial_body_bytes_unknown"] = True
            event["unknown_body_bytes_upper_bound"] = 65536+1
            raise ValueError("Workday POST redirects are not followed")
        content = _read_body(response, sock, deadline=deadline, limit=MAX_BYTES, event=event)
        result = httpx.Response(response.status, headers=dict(response.getheaders()), content=content,
                                request=httpx.Request("POST", url, content=body))
        result.extensions["ss_http_usage"] = usage.snapshot()
        return result
    except TimeoutError as exc:
        if event is not None:
            event["error"] = "ReadTimeout"
        failure = httpx.ReadTimeout("Public Workday POST timed out")
        usage.annotate(failure)
        raise failure from exc
    except (OSError, http.client.HTTPException) as exc:
        if guard is not None and guard.expired.is_set():
            if event is not None:
                event["error"] = "ReadTimeout"
            failure = httpx.ReadTimeout("Public Workday POST deadline exceeded")
            usage.annotate(failure)
            raise failure from exc
        if event is not None:
            event["error"] = "RequestError"
        failure = httpx.RequestError("Public Workday POST failed")
        usage.annotate(failure)
        raise failure from exc
    except Exception as exc:
        if event is not None:
            event["error"] = type(exc).__name__
        usage.annotate(exc)
        raise
    finally:
        if guard is not None:
            guard.cancel()
        if connection is not None:
            connection.close()
