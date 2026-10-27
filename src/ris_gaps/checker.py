"""Decide which KG-schema properties are missing from a RIS record."""

from __future__ import annotations

import re
from typing import Any

from .spec import FieldSpec, Spec

RIS_RECORD_URL = "https://ris.uni-paderborn.de/record/{id}"

PAGE_SEPARATOR = re.compile(r"\s*[-‐-―−]+\s*")  # -, ‐, ‑, ‒, –, —, ―, −
UNKNOWN_LANGUAGES = {"und", "zxx", "mul", ""}
INITIALS_ONLY = re.compile(r"^(?:[A-ZÄÖÜ]\.?[\s-]*)+$")


def is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0 or all(is_empty(v) for v in (value.values() if isinstance(value, dict) else value))
    return False


def resolve(record: dict, path: str) -> list[Any]:
    """Values at a path like 'publication_identifier.issn' or 'abstract[].text'."""
    values: list[Any] = [record]
    for part in path.split("."):
        is_list = part.endswith("[]")
        key = part[:-2] if is_list else part
        nxt: list[Any] = []
        for v in values:
            if not isinstance(v, dict) or key not in v:
                continue
            child = v[key]
            if is_list:
                nxt.extend(child if isinstance(child, list) else [child])
            else:
                nxt.append(child)
        values = nxt
    return [v for v in values if not is_empty(v)]


def split_pages(page: Any) -> tuple[str | None, str | None]:
    if is_empty(page):
        return None, None
    parts = [p for p in PAGE_SEPARATOR.split(str(page).strip()) if p]
    start = parts[0] if parts else None
    end = parts[1] if len(parts) > 1 else None
    return start, end


def _field_value(record: dict, f: FieldSpec) -> Any:
    """The value that satisfies the field, or None if it is missing."""
    if f.check in ("page_start", "page_end"):
        article_number = resolve(record, "article_number")
        if article_number:
            return {"article_number": article_number[0]}
        start, end = split_pages(record.get("page"))
        return start if f.check == "page_start" else end
    if f.check == "language":
        codes = [str(c).strip().lower() for c in resolve(record, "language[].iso")]
        known = [c for c in codes if c not in UNKNOWN_LANGUAGES]
        return known or None
    for path in f.ris:
        found = resolve(record, path)
        if found:
            return found[0] if len(found) == 1 else found
    return None


def check_author(author: dict, position: int, spec: Spec) -> dict:
    missing, issues = [], []
    for f in spec.author_fields:
        if f.check == "name":
            first = (author.get("first_name") or "").strip()
            last = (author.get("last_name") or "").strip()
            if not first or not last:
                missing.append({"kg_property": f.kg_property, "field": f.label})
            elif INITIALS_ONLY.match(first):
                issues.append({"kg_property": f.kg_property, "field": f.label,
                               "issue": f"first name is only initials: {first!r}"})
            continue
        if not any(resolve(author, p) for p in f.ris):
            missing.append({"kg_property": f.kg_property, "field": f.label})
    result = {
        "position": position,
        "full_name": author.get("full_name")
        or " ".join(x for x in (author.get("first_name"), author.get("last_name")) if x),
        "ris_person_id": author.get("id"),
        "orcid": author.get("orcid"),
        "missing": missing,
    }
    if issues:
        result["issues"] = issues
    if author.get("id"):
        # A RIS person id marks a Paderborn University member, but not where they
        # worked when this paper was published.
        result["hint"] = "has a UPB person id; affiliation at publication time still unverified"
    return result


def check_record(record: dict, spec: Spec) -> dict:
    ris_type = record.get("type", "")
    missing_required, missing_optional, present = [], [], []
    for f in spec.fields:
        level = f.level_for(ris_type)
        if level is None:
            continue
        value = _field_value(record, f)
        entry = {"kg_property": f.kg_property, "field": f.label, "ris_fields": f.ris}
        if value is None:
            (missing_required if level == "required" else missing_optional).append(entry)
        else:
            present.append({"kg_property": f.kg_property, "field": f.label, "level": level})

    n_required = len(missing_required) + sum(1 for p in present if p["level"] == "required")
    completeness = round(1 - len(missing_required) / n_required, 3) if n_required else 1.0
    authors = [check_author(a, i, spec) for i, a in enumerate(record.get("author") or [], start=1)]

    return {
        "ris_id": record.get("_id"),
        "ris_url": RIS_RECORD_URL.format(id=record.get("_id")),
        "type": ris_type,
        "type_known": ris_type in spec.known_types,
        "year": record.get("year"),
        "title": record.get("title"),
        "doi": record.get("doi"),
        "completeness": completeness,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "present": present,
        "authors": authors,
    }
