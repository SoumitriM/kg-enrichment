"""Cached, per-host throttled JSON client for the free metadata APIs."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

# Minimum seconds between requests to one host (well under each service's published limit).
HOST_INTERVAL = {
    "api.openalex.org": 0.2,
    "api.crossref.org": 0.5,
    "api.unpaywall.org": 0.2,
    "pub.orcid.org": 0.2,
    "api.semanticscholar.org": 3.0,  # no key: shared, strict rate limit
    "doi.org": 0.3,
    "api.springernature.com": 1.0,
    "api.elsevier.com": 0.2,  # Scopus: weekly quota per key (D65)
}
SECRET_PARAMS = {"api_key"}


class ApiClient:
    def __init__(self, cache_dir: Path, contact: str | None = None, timeout: float = 30.0):
        ua = "ris-gaps/0.1 (ris-fill)" + (f" (mailto:{contact})" if contact else "")
        self.contact = contact
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._http = httpx.Client(timeout=timeout, headers={"User-Agent": ua, "Accept": "application/json"},
                                  follow_redirects=True)
        self._last: dict[str, float] = {}
        self.calls: dict[str, int] = {}
        self.backoffs: dict[str, int] = {}

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None) -> dict | None:
        """GET a JSON document; None on 404. Responses (including 404s) are cached on disk. headers (an API key) are
        sent but never cached or part of the cache key."""
        params = dict(params or {})
        host = urlparse(url).hostname or ""
        if self.contact and host in ("api.openalex.org", "api.crossref.org"):
            params["mailto"] = self.contact
        public = {k: v for k, v in params.items() if k not in SECRET_PARAMS}  # API keys never reach the cache
        key = hashlib.sha1((url + json.dumps(public, sort_keys=True)).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["body"]

        for attempt in range(5):
            wait = HOST_INTERVAL.get(host, 0.5) - (time.monotonic() - self._last.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            resp = self._http.get(url, params=params, headers=headers)
            self._last[host] = time.monotonic()
            self.calls[host] = self.calls.get(host, 0) + 1
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 4:
                self.backoffs[host] = self.backoffs.get(host, 0) + 1
                time.sleep(float(resp.headers.get("retry-after", 2 ** attempt * 2)))
                continue
            if resp.status_code in (404, 422):
                body = None
            else:
                if resp.is_error:  # the message names the URL without its key
                    raise RuntimeError(f"HTTP {resp.status_code} for {resp.url.copy_remove_param('api_key')}")
                body = resp.json()
            shown = resp.url.copy_remove_param("api_key") if "api_key" in params else resp.url
            path.write_text(json.dumps({"url": str(shown), "body": body}, ensure_ascii=False), encoding="utf-8")
            return body
        raise RuntimeError("unreachable")
