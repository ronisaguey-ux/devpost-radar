"""Polite HTTP client: one user agent, retries with backoff, and a disk cache.

Hitting a hackathon listing means one request per event, so an uncached run is
~70 requests.  The cache makes re-runs free and makes the tool usable offline
against a previous scan.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# `urllib` is rejected with 403 by Devpost's edge for the per-event subdomains,
# while `curl` on the same machine gets a 200 from the same URL — the edge is
# fingerprinting the TLS/HTTP2 handshake, not the headers.  curl negotiates
# HTTP/2 and a mainstream fingerprint, so it is the preferred transport; urllib
# stays as the fallback for machines without curl.
_CURL = shutil.which("curl")
DEFAULT_CACHE = os.path.join(
    os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "devpost-radar"
)


class Fetcher:
    def __init__(
        self,
        cache_dir: str | None = None,
        ttl: int = 6 * 3600,
        timeout: int = 25,
        offline: bool = False,
    ):
        self.cache_dir = cache_dir or DEFAULT_CACHE
        self.ttl = ttl
        self.timeout = timeout
        self.offline = offline
        self.hits = 0
        self.misses = 0
        os.makedirs(self.cache_dir, exist_ok=True)

    def _path(self, url: str) -> str:
        return os.path.join(
            self.cache_dir, hashlib.sha256(url.encode()).hexdigest()[:24] + ".json"
        )

    def get(self, url: str, *, ttl: int | None = None) -> str:
        """Return the body of `url`, served from cache when fresh."""
        path = self._path(url)
        ttl = self.ttl if ttl is None else ttl
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    blob = json.load(fh)
                if self.offline or (time.time() - blob["at"]) < ttl:
                    self.hits += 1
                    return blob["body"]
            except (OSError, ValueError, KeyError):
                pass
        if self.offline:
            raise RuntimeError(f"offline and not cached: {url}")

        body = self._fetch(url)
        self.misses += 1
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"url": url, "at": time.time(), "body": body}, fh)
        os.replace(tmp, path)
        return body

    def _fetch(self, url: str, attempts: int = 3) -> str:
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                return self._fetch_once(url)
            except urllib.error.HTTPError as exc:
                last = exc
                # A 4xx is a real answer from the server; do not hammer it.
                if 400 <= exc.code < 500 and exc.code != 429:
                    raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = exc
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"failed after {attempts} attempts: {url} ({last})")

    def _fetch_once(self, url: str) -> str:
        if _CURL:
            return self._curl(url)
        return self._urllib(url)

    def _curl(self, url: str) -> str:
        # NOTE: do NOT send an explicit Accept header. Devpost's edge returns 403
        # for `Accept: text/html,...` on its event subdomains while serving 200
        # to the default `*/*`, and the listing API answers fine to `*/*` too.
        # Measured, not guessed: `-H 'Accept: text/html'` -> 403, no Accept -> 200.
        proc = subprocess.run(
            [
                _CURL, "-sSL", "--compressed", "--http2",
                "--max-time", str(self.timeout),
                "-A", UA,
                "-H", "Accept-Language: en-US,en;q=0.9",
                "-w", "\n%{http_code}",
                url,
            ],
            capture_output=True,
            timeout=self.timeout + 10,
        )
        body = proc.stdout.decode("utf-8", "replace")
        head, _, code = body.rpartition("\n")
        code = code.strip()
        if code.isdigit() and int(code) >= 400:
            raise urllib.error.HTTPError(url, int(code), f"HTTP {code}", None, None)
        if proc.returncode != 0 and not head:
            raise OSError((proc.stderr.decode("utf-8", "replace") or "")[:200])
        return head

    def _urllib(self, url: str) -> str:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": UA,
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read().decode("utf-8", "replace")

    def get_json(self, url: str, **kw):
        return json.loads(self.get(url, **kw))

    @property
    def stats(self) -> dict[str, int]:
        return {"cache_hits": self.hits, "network": self.misses}
