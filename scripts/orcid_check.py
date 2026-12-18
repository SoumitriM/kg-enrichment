"""Check every ORCID the workflow accepted against the name on that person's public ORCID record.

An ORCID is right for an author when the record's family name (or one of its other names) is the author's surname
and the first initials fit; wrong when the record names someone else; unknown when the record shows no name.
The authors' names come from RIS, the paper (blind read, if any) and OpenAlex. Records are fetched once from
pub.orcid.org (free, no key) and cached with the run's API cache.

  uv run python scripts/orcid_check.py [--run output/runs/v2-15papers]
Writes <run>/orcid_check.json: {"<ris_id>|<position>": {"orcid", "verdict": right|wrong|unknown, "profile", "author"}}.
component_stats.py and nopdf_stats.py use it as the answer for ORCIDs the paper doesn't print.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ris_gaps.fill.agreement import _umlaut_fold  # noqa: E402
from ris_gaps.fill.http import ApiClient  # noqa: E402


def tokens(name: str) -> list[str]:
    """'Preuß, Mike' and 'Mike Preuss' -> ['mike', 'preuss']; accents, hyphens and ä/ae ('Schoeppner' = 'Schöppner') dropped."""
    name = str(name or "")
    if "," in name:
        last, first = name.split(",", 1)
        name = f"{first} {last}"
    name = unicodedata.normalize("NFKD", name.replace("ß", "ss"))
    name = "".join(c for c in name if not unicodedata.combining(c)).lower()
    return [_umlaut_fold(t) for t in re.sub(r"[^a-z ]+", " ", name).split()]


def fits(author: str, given: str, family: str) -> bool:
    """The author's surname is the record's family name (any part of a double name) and the first initials agree."""
    a, fam, giv = tokens(author), tokens(family), tokens(given)
    if not a or not fam:
        return False
    surname_ok = bool(set(fam) & set(a[-2:])) or "".join(fam) in "".join(a)
    # any given name's initial: "L. Darrell Whitley" goes by Darrell
    initial_ok = not giv or len(a) < 2 or a[0][0] in {g[0] for g in giv}
    if surname_ok and initial_ok:
        return True
    # given and family name swapped in the record ("Jing Ning" for N. Jing)
    return bool(giv) and bool(set(giv) & set(a[-2:])) and (len(a) < 2 or a[0][0] in {f[0] for f in fam})


def profile(api: ApiClient, orcid: str) -> dict:
    p = api.get_json(f"https://pub.orcid.org/v3.0/{orcid}/person") or {}
    n = p.get("name") or {}
    val = lambda k: ((n.get(k) or {}).get("value") or "")
    others = [o.get("content") for o in (p.get("other-names") or {}).get("other-name") or [] if o.get("content")]
    return {"given": val("given-names"), "family": val("family-name"), "other": others}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, default=ROOT / "output/runs/v2-15papers")
    ap.add_argument("--raw", type=Path, default=ROOT / "output/ris/raw_records.json", help="the run's RIS records")
    a = ap.parse_args()
    run = a.run.resolve()
    raw = {str(r["_id"]): r for r in json.loads(a.raw.read_text(encoding="utf-8"))}
    out = {}
    with ApiClient(run / "cache" / "api") as api:
        for p in json.loads((run / "final_metadata.json").read_text(encoding="utf-8")):
            rid = p["ris_id"]
            br = run / "blind_read" / f"{rid}.json"
            printed = [x["name"] for x in json.loads(br.read_text()).get("authors") or []] if br.exists() else []
            ris_authors = (raw.get(rid) or {}).get("author") or []
            for part in ("decisions", "ris_checks"):
                for key, d in p[part].items():
                    if not key.endswith(":orcid") or not str(d.get("status")).startswith("verified") or not d.get("value"):
                        continue
                    pos = int(key[6:key.index(":")])
                    names = [n for n in (
                        (ris_authors[pos - 1].get("full_name") if pos <= len(ris_authors) else None),
                        (printed[pos - 1] if pos <= len(printed) else None),
                        d.get("author_name"),
                        *[s.get("value") for s in (p["ris_checks"].get(f"author{pos}:name") or {}).get("support") or []]) if n]
                    prof = profile(api, str(d["value"]))
                    if not prof["family"] and not prof["other"]:
                        verdict = "unknown"
                    else:
                        cands = [(prof["given"], prof["family"])] + [(" ".join(tokens(o)[:-1]), (tokens(o) or [""])[-1]) for o in prof["other"]]
                        verdict = "right" if any(fits(n, g, f) for n in names for g, f in cands) else "wrong"
                    out[f"{rid}|{pos}"] = {"orcid": d["value"], "verdict": verdict, "author": names[:3],
                                           "profile": f'{prof["given"]} {prof["family"]}'.strip() or None, "other_names": prof["other"]}
    (run / "orcid_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    c = Counter(v["verdict"] for v in out.values())
    print(f"{len(out)} accepted ORCIDs checked: {dict(c)} -> {(run / 'orcid_check.json').relative_to(ROOT)}")
    for k, v in out.items():
        if v["verdict"] == "wrong":
            print(f"  wrong? {k}: {v['orcid']} is '{v['profile']}' (author: {v['author'][:2]})")


if __name__ == "__main__":
    main()
