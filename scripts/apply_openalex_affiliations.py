"""Apply the OpenAlex affiliation rule (D58: one text per institution) and the author-list rule (D61: "Last, First"
display names) to a run's saved results, without re-running it.

Reads the OpenAlex answers already in <run>/cache/api, finds each author the way the workflow does (`_api_author`) and
replaces OpenAlex's affiliation value in <run>/final_metadata.json with `openalex_affiliations(...)`, and OpenAlex's
author list (surnames) with `display_surname` of each display name. Only OpenAlex's
own values change: the accepted values, their status and every other source stay as they are.

  uv run python scripts/apply_openalex_affiliations.py --run output/runs/v2-15papers --raw output/ris/raw_records.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src")]
from ris_gaps.fill.apis import AFFILIATION, _api_author, display_surname, openalex_affiliations  # noqa: E402


def cached_works(cache: Path) -> dict:
    """{OpenAlex work id (W…): work} from every cached OpenAlex answer, search results included."""
    out = {}
    for f in cache.glob("*.json"):
        body = json.loads(f.read_text(encoding="utf-8")).get("body")
        for w in ([body] if isinstance(body, dict) and "authorships" in body else []) + \
                 [r for r in ((body or {}).get("results") or [] if isinstance(body, dict) else []) if isinstance(r, dict)]:
            if str(w.get("id", "")).startswith("https://openalex.org/W") and "authorships" in w:
                out[w["id"].rsplit("/", 1)[-1]] = w
    return out


def _replace_openalex(d: dict, new) -> int:
    """Put `new` where OpenAlex alone gave the value; a value shared with other sources stays."""
    changed = 0
    for c in d.get("support") or []:
        if c.get("family") == "openalex" and new and c.get("value") != new:
            c["value"], changed = new, changed + 1
    for a in d.get("alternatives") or []:
        if (a.get("families") or []) == ["openalex"] and new and a.get("value") != new:
            a["value"], changed = new, changed + 1
    return changed


def correct(paper: dict, raw: dict, work: dict | None) -> int:
    """Replace OpenAlex's affiliation values and author list in one paper of final_metadata; returns how many changed."""
    if not work:
        return 0
    authors, changed = raw.get("author") or [], 0
    surnames = [display_surname((a.get("author") or {}).get("display_name"))
                for a in work.get("authorships") or [] if (a.get("author") or {}).get("display_name")]
    for part in ("decisions", "ris_checks"):
        if "authors" in (paper.get(part) or {}):
            changed += _replace_openalex(paper[part]["authors"], surnames)
        for key, d in (paper.get(part) or {}).items():
            m = re.match(rf"author(\d+):{re.escape(AFFILIATION)}$", key)
            if not m or not 0 < int(m.group(1)) <= len(authors):
                continue
            pos = int(m.group(1))
            _, oa_a = _api_author({"crossref": None, "openalex": work}, authors[pos - 1], pos, len(authors))
            changed += _replace_openalex(d, openalex_affiliations(oa_a or {}))
    return changed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--raw", type=Path, required=True, help="the run's raw RIS records")
    a = ap.parse_args()
    works = cached_works(a.run / "cache" / "api")
    raw = {str(r["_id"]): r for r in json.loads(a.raw.read_text(encoding="utf-8"))}
    final_file = a.run / "final_metadata.json"
    final = json.loads(final_file.read_text(encoding="utf-8"))
    total, papers = 0, 0
    for p in final:
        wf = a.run / "work" / f"{p['ris_id']}.json"
        oa_id = json.loads(wf.read_text(encoding="utf-8"))["match"].get("openalex_id") if wf.exists() else None
        n = correct(p, raw.get(p["ris_id"], {}), works.get(str(oa_id or "").rsplit("/", 1)[-1]))
        total, papers = total + n, papers + bool(n)
    final_file.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(works)} cached OpenAlex works; OpenAlex affiliation / author-list values changed: {total} in {papers} papers -> {final_file}")


if __name__ == "__main__":
    main()
