"""Read-only client for the LibreCat export of ris.uni-paderborn.de."""

from __future__ import annotations

import time
import unicodedata
from collections import Counter

import httpx

BASE_URL = "https://ris.uni-paderborn.de"
PAGE_SIZE = 300  # the export endpoint never returns more than 300 per request


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).casefold().strip()


class RisClient:
    def __init__(self, base_url: str = BASE_URL, contact: str | None = None,
                 delay: float = 1.0, timeout: float = 60.0):
        ua = "ris-gaps/0.1" + (f" (mailto:{contact})" if contact else "")
        self.base_url = base_url.rstrip("/")
        self.delay = delay
        self._http = httpx.Client(timeout=timeout, headers={"User-Agent": ua}, follow_redirects=True)
        self._last = 0.0

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _get(self, params: dict) -> list[dict]:
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(4):
            resp = self._http.get(f"{self.base_url}/export", params=params)
            self._last = time.monotonic()
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            resp.raise_for_status()
            try:
                return resp.json()
            except ValueError as e:
                raise RuntimeError(f"RIS did not return JSON for {resp.url} (bad CQL query?)") from e
        raise RuntimeError("unreachable")

    def export(self, *, cql: str | None = None, q: str | None = None,
               sort: str | None = "id.asc", limit: int = 100) -> list[dict]:
        """Fetch up to `limit` records, paging through the export endpoint."""
        records: list[dict] = []
        start = 0
        while len(records) < limit:
            params = {"fmt": "json", "limit": min(PAGE_SIZE, limit - len(records)), "start": start}
            if cql:
                params["cql"] = cql
            if q:
                params["q"] = q
            if sort:
                params["sort"] = sort
            page = self._get(params)
            if not page:
                break
            records.extend(page)
            start += len(page)
            if len(page) < params["limit"]:
                break
        return records[:limit]

    def find_person_id(self, name: str) -> str:
        """Resolve 'First Last' (or 'Last, First') to a RIS person id."""
        if "," in name:
            last, first = (p.strip() for p in name.split(",", 1))
        else:
            *first_parts, last = name.split()
            first = " ".join(first_parts)
        ids: Counter[str] = Counter()
        for rec in self.export(q=last, sort=None, limit=PAGE_SIZE):
            for person in (rec.get("author") or []) + (rec.get("editor") or []):
                if (person.get("id") and _norm(person.get("last_name")) == _norm(last)
                        and _norm(person.get("first_name")).startswith(_norm(first))):
                    ids[person["id"]] += 1
        if not ids:
            raise LookupError(f"no RIS person id found for {name!r}")
        return ids.most_common(1)[0][0]
