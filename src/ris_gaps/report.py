"""Assemble the JSON report."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from . import __version__
from .spec import Spec


def build_report(results: list[dict], spec: Spec, query: dict) -> dict:
    required = Counter(m["field"] for r in results for m in r["missing_required"])
    optional = Counter(m["field"] for r in results for m in r["missing_optional"])
    author_missing = Counter(m["field"] for r in results for a in r["authors"] for m in a["missing"])
    n_authors = sum(len(r["authors"]) for r in results)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": f"ris-gaps {__version__}",
        "query": query,
        "schema_source": "UPB knowledge graph, http://upbkg.data.dice-research.org/sparql",
        "not_checked": spec.not_checked,
        "summary": {
            "records": len(results),
            "records_by_type": dict(Counter(r["type"] for r in results).most_common()),
            "records_complete": sum(1 for r in results if not r["missing_required"]),
            "average_completeness": round(sum(r["completeness"] for r in results) / len(results), 3)
            if results else None,
            "missing_required_counts": dict(required.most_common()),
            "missing_optional_counts": dict(optional.most_common()),
            "authors_checked": n_authors,
            "author_missing_counts": dict(author_missing.most_common()),
            "authors_with_initials_only": sum(1 for r in results for a in r["authors"] if a.get("issues")),
            "unknown_types": sorted({r["type"] for r in results if not r["type_known"]}),
        },
        "records": results,
    }
