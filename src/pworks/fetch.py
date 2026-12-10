"""Polite HTTP fetching: per-host rate limits, retries, and content-hashed snapshots on disk."""
from __future__ import annotations

import gzip
import hashlib
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from . import config


@dataclass
class Response:
    url: str
    status: int
    content: bytes
    headers: dict
    content_hash: str

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        import json
        return json.loads(self.content)


class HostThrottle:
    def __init__(self, delay: float):
        self.delay = delay
        self.last: dict[str, float] = {}
        self.lock = threading.Lock()

    def wait(self, host: str) -> None:
        with self.lock:
            now = time.monotonic()
            nxt = self.last.get(host, 0) + self.delay
            sleep = max(0.0, nxt - now)
            self.last[host] = now + sleep
        if sleep:
            time.sleep(sleep)


_throttle = HostThrottle(config.PER_HOST_DELAY)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def store_blob(content: bytes, kind: str = "snapshots") -> str:
    h = sha256(content)
    key = f"{kind}/{h[:2]}/{h}.gz"
    path = config.DATA_DIR / key
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(content))
    return key


def load_blob(key: str) -> bytes:
    return gzip.decompress((config.DATA_DIR / key).read_bytes())


class Fetcher:
    """One Fetcher per crawl. Counts requests and records snapshots for the source."""

    def __init__(self, source_id: int | None = None, conn=None, timeout: float = 45.0):
        self.source_id = source_id
        self.conn = conn
        self.requests = 0
        self.client = httpx.Client(
            headers={"User-Agent": config.USER_AGENT, "Accept": "*/*"},
            timeout=timeout,
            follow_redirects=True,
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def request(self, method: str, url: str, *, snapshot: bool = True, retries: int = 3, **kw) -> Response:
        host = urlparse(url).netloc
        last_exc = None
        for attempt in range(retries):
            _throttle.wait(host)
            self.requests += 1
            try:
                r = self.client.request(method, url, **kw)
            except httpx.HTTPError as e:
                last_exc = e
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                retry_after = r.headers.get("retry-after")
                time.sleep(float(retry_after) if retry_after and retry_after.isdigit() else 2 ** (attempt + 1))
                continue
            resp = Response(str(r.url), r.status_code, r.content, dict(r.headers), sha256(r.content))
            if snapshot and self.conn is not None:
                self._snapshot(resp)
            return resp
        raise RuntimeError(f"fetch failed for {url}: {last_exc}")

    def get(self, url: str, **kw) -> Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> Response:
        return self.request("POST", url, **kw)

    def _snapshot(self, resp: Response) -> None:
        key = store_blob(resp.content)
        self.conn.execute(
            "INSERT INTO snapshot (source_id, url, http_status, content_hash, bytes, storage_key) VALUES (%s,%s,%s,%s,%s,%s)",
            (self.source_id, resp.url, resp.status, resp.content_hash, len(resp.content), key),
        )
