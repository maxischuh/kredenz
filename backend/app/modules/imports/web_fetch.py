"""Fetch one public web page or image that a person asked for.

Kredenz runs inside a home network and has no passwords, so a pasted address must never
reach a router, NAS or another container. Every hop is resolved once, checked, and connected
to by exactly the checked address, which also rules out DNS answers that change in between.
"""
from dataclasses import dataclass
import http.client
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
import zlib

from app.modules.imports.parser import ImportFailure, limit, safe_url

PAGE_BYTES = 5 * 1024 * 1024
IMAGE_BYTES = 10 * 1024 * 1024
REDIRECTS = 5
STEP_SECONDS = 10
TOTAL_SECONDS = 30
PORTS = {'http': 80, 'https': 443}
NAT64 = ipaddress.ip_network('64:ff9b::/96')
GLOBAL_IPV6 = ipaddress.ip_network('2000::/3')


@dataclass(frozen=True)
class Download:
    url: str
    content_type: str
    body: bytes


def web_address(value: str) -> str:
    """Return a requestable ASCII address, or fail. Addresses copied without https:// are accepted."""
    value = value.strip()
    if not re.match(r'[a-z][a-z0-9+.-]*:', value, re.I):
        value = 'https://' + value
    if safe_url(value) is None:
        raise ImportFailure('INVALID_URL')
    parts = urlsplit(value)
    scheme = parts.scheme.casefold()
    try:
        host = parts.hostname if ':' in parts.hostname else parts.hostname.encode('idna').decode('ascii').casefold()
    except UnicodeError:
        raise ImportFailure('INVALID_URL') from None
    if not re.fullmatch(r'[a-z0-9._:-]+', host) or parts.port not in (None, PORTS[scheme]):
        raise ImportFailure('INVALID_URL')
    keep = "%/:@!$&'()*+,;=~-._"
    return urlunsplit((scheme, f'[{host}]' if ':' in host else host, quote(parts.path, safe=keep) or '/', quote(parts.query, safe=keep + '?'), ''))


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.sixtofour or ip.teredo:
            return False
        # These forms carry an IPv4 address that decides where the connection really goes.
        inner = ip.ipv4_mapped or (ipaddress.ip_address(int(ip) & 0xffffffff) if ip in NAT64 else None)
        if inner is None and ip not in GLOBAL_IPV6:
            return False
        ip = inner or ip
    return ip.is_global and not ip.is_multicast


def _connect(host: str, port: int) -> socket.socket:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ImportFailure('PAGE_UNREACHABLE', 502) from None
    addresses = list(dict.fromkeys(item[4][0] for item in found))
    if not addresses or not all(is_public(address) for address in addresses):
        raise ImportFailure('PRIVATE_ADDRESS')
    error = None
    for address in addresses[:4]:
        try:
            return socket.create_connection((address, port), timeout=STEP_SECONDS)
        except OSError as reason:
            error = reason
    raise error


def _read(response, encoding: str, maximum: int, name: str, deadline: float) -> bytes:
    unpack = zlib.decompressobj(47) if encoding in ('gzip', 'x-gzip', 'deflate') else None
    body = bytearray()
    while chunk := response.read1(65536):
        if time.monotonic() > deadline:
            raise TimeoutError
        body += unpack.decompress(chunk, maximum + 1 - len(body)) if unpack else chunk
        if len(body) > maximum:
            limit(name, maximum)
    return bytes(body)


def _request(url: str, accept: str, maximum: int, name: str, deadline: float):
    """Return the next address of a redirect, or the finished download."""
    parts = urlsplit(url)
    connection = http.client.HTTPConnection(parts.hostname, timeout=STEP_SECONDS)
    try:
        connection.sock = _connect(parts.hostname, PORTS[parts.scheme])
        if parts.scheme == 'https':
            connection.sock = ssl.create_default_context().wrap_socket(connection.sock, server_hostname=parts.hostname)
        connection.request('GET', urlunsplit(('', '', parts.path, parts.query, '')), headers={
            'User-Agent': 'Mozilla/5.0 (compatible; Kredenz recipe import)', 'Accept': accept,
            'Accept-Language': 'de,en;q=0.8', 'Accept-Encoding': 'gzip', 'Connection': 'close'})
        response = connection.getresponse()
        location = response.getheader('Location')
        if response.status in (301, 302, 303, 307, 308) and location:
            return urljoin(url, location), None
        if response.status in (404, 410):
            raise ImportFailure('PAGE_NOT_FOUND')
        if response.status in (401, 402, 403, 406, 429, 451, 503):
            raise ImportFailure('PAGE_REFUSED', 502)
        if response.status != 200:
            raise ImportFailure('PAGE_UNREACHABLE', 502)
        encoding = response.getheader('Content-Encoding', '').strip().casefold()
        return None, Download(url, response.getheader('Content-Type', ''), _read(response, encoding, maximum, name, deadline))
    finally:
        connection.close()


def fetch(url: str, *, image: bool = False) -> Download:
    accept, maximum, name = ('image/jpeg,image/png,image/webp,image/gif', IMAGE_BYTES, 'image_bytes') if image \
        else ('text/html,application/xhtml+xml', PAGE_BYTES, 'page_bytes')
    deadline = time.monotonic() + TOTAL_SECONDS
    try:
        for _ in range(REDIRECTS + 1):
            url, download = _request(web_address(url), accept, maximum, name, deadline)
            if download:
                return download
            if time.monotonic() > deadline:
                break
    except (OSError, http.client.HTTPException, zlib.error, ValueError):
        pass
    raise ImportFailure('PAGE_UNREACHABLE', 502)
