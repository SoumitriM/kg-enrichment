"""KG report: how the UPB KG compares with the checked workflow values (read-only; the KG is never changed).

Reads output/runs/v2-15papers/kg_comparison.json (written by build_excel.py --final) and prints markdown tables:
coverage before / after, KG values that are wrong and can be corrected, missing values that can be filled,
their sources, and what still needs review. Also writes output/runs/v2-15papers/kg_report.csv (one row per value).
Values are workflow values, not yet hand checked.
Run: uv run --group reports python scripts/kg_report.py
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
import sys
RUN = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "output/runs/v2-15papers"  # a run folder with kg_comparison.json


def category(v):
    if v["state"] == "not_compared":
        return None
    if v["kg_has_value"]:
        return {"ok": "KG correct", "differs": "KG wrong → correction found"}.get(v["state"], "KG value, needs review")
    if v["state"] == "differs":
        return "KG missing → value found"
    if v["state"] == "ok":
        return "KG correctly empty"  # the paper was read and prints no value (D29, provisional)
    if v["key"] == "DOI" and v["route"] == "Review: no source":
        return "KG correctly empty"  # no DOI anywhere: the paper has none (decisions.md D27)
    if v["route"] == "Review: no source":
        return "KG missing, not found anywhere"
    return "KG missing, needs review" if v["route"] else "KG missing, not checked"


CORRECT, WRONG, VALUE_REVIEW = "KG correct", "KG wrong → correction found", "KG value, needs review"
EMPTY_OK, FILLED, MISSING_REVIEW = "KG correctly empty", "KG missing → value found", "KG missing, needs review"
NOWHERE, UNCHECKED = "KG missing, not found anywhere", "KG missing, not checked"
ORDER = [CORRECT, WRONG, VALUE_REVIEW, EMPTY_OK, FILLED, MISSING_REVIEW, NOWHERE, UNCHECKED]


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "–"


def main():
    values = json.loads((RUN / "kg_comparison.json").read_text(encoding="utf-8"))
    rows = [v | {"category": category(v)} for v in values if category(v)]
    c = Counter(r["category"] for r in rows)
    n = len(rows)
    has = c[CORRECT] + c[WRONG] + c[VALUE_REVIEW]
    missing = c[FILLED] + c[MISSING_REVIEW] + c[NOWHERE] + c[UNCHECKED]
    papers = len({r["ris_id"] for r in rows})

    print(f"## KG vs. checked values: {papers} papers, {n} KG values compared\n")
    print("| | Values | Share |\n|---|---|---|")
    for k in ORDER:
        print(f"| {k} | {c[k]} | {pct(c[k], n)} |")
    print("\n| | Before | After applying the found values |\n|---|---|---|")
    print(f"| KG has a value (or is rightly empty) | {has + c[EMPTY_OK]} of {n} ({pct(has + c[EMPTY_OK], n)}) | "
          f"{has + c[EMPTY_OK] + c[FILLED]} of {n} ({pct(has + c[EMPTY_OK] + c[FILLED], n)}) |")
    print(f"| KG value confirmed correct | {c[CORRECT]} | {c[CORRECT] + c[WRONG] + c[FILLED]} |")
    print(f"| KG value wrong | {c[WRONG]} of {has} with a value ({pct(c[WRONG], has)}) | 0 (all have a correction) |")
    print(f"| KG value missing | {missing} ({pct(missing, n)}) | {missing - c[FILLED]} ({pct(missing - c[FILLED], n)}) |")
    print(f"\nOf the {has} KG values, {pct(c[WRONG], has)} are wrong and have a correction and {pct(c[VALUE_REVIEW], has)} "
          f"need review; of the {missing} missing ones, {pct(c[FILLED], missing)} can be filled.\n")

    by_key = defaultdict(Counter)
    for r in rows:
        by_key[r["key"]][r["category"]] += 1
    print("## By key\n")
    print("| Key | Correct | Wrong → corrected | Value, review | Missing → filled | Missing, review | Missing, nowhere |")
    print("|---|---|---|---|---|---|---|")
    for key, k in sorted(by_key.items(), key=lambda x: -sum(x[1].values())):
        print(f"| {key} | " + " | ".join(str(k[o]) for o in (CORRECT, WRONG, VALUE_REVIEW, FILLED, MISSING_REVIEW, NOWHERE)) + " |")

    print("\n## Sources of the corrections and fills\n")
    print("| Sources | Corrections | Fills |\n|---|---|---|")
    src = defaultdict(Counter)
    for r in rows:
        if r["category"] in (WRONG, FILLED):
            src[r["sources"] or "[]"][r["category"]] += 1
    for s, k in sorted(src.items(), key=lambda x: -sum(x[1].values())):
        print(f"| {s} | {k[WRONG]} | {k[FILLED]} |")

    print("\n## Why values need review\n")
    print("| Reason | KG has a value | KG missing |\n|---|---|---|")
    why = defaultdict(Counter)
    for r in rows:
        if "review" in r["category"] or "nowhere" in r["category"]:
            why[r["route"] or "not checked"][r["kg_has_value"]] += 1
    for w, k in sorted(why.items(), key=lambda x: -sum(x[1].values())):
        print(f"| {w} | {k[True]} | {k[False]} |")

    duplicates(sorted({r["ris_id"] for r in rows}, key=int))

    with (RUN / "kg_report.csv").open("w", newline="", encoding="utf-8") as fh:
        cols = ["ris_id", "key", "author", "category", "kg_value", "workflow_value", "corrected", "sources", "route"]
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (int(r["ris_id"]), r["key"], r["author"] or 0)))
    print(f"\n(one row per value: {RUN / 'kg_report.csv'})")


def duplicates(ids):
    """D34 (provisional): duplicate KG nodes count as KG errors, separately from wrong values."""
    def person_key(name):
        last, _, first = name.partition(",")
        return (last.strip().lower(), first.strip()[:1].lower())
    found = []
    for rid in ids:
        f = REPO / f"output/kg/papers/{rid}.json"
        if not f.exists():
            continue
        kg = json.loads(f.read_text(encoding="utf-8"))
        for role in ("authors", "editors"):
            keys = Counter(person_key(p["names"][0]) for p in kg[role] if p["names"])
            for k, n in keys.items():
                if n > 1:
                    found.append((rid, f"{role[:-1]} stored {n} times", f"{k[0].title()}, {k[1].upper()}."))
            for p in kg[role]:
                if len(p.get("orcids") or []) > 1:
                    found.append((rid, f"one {role[:-1]} node with {len(p['orcids'])} ORCIDs", p["names"][0]))
        for part, label in (("venue", "venue"), ("publisher", "publisher")):
            if len(kg[part]) > 1:
                found.append((rid, f"{len(kg[part])} {label} nodes", "; ".join(n for v in kg[part] for n in v["names"][:1])))
    print("\n## KG structural errors (duplicate nodes)\n")
    print(f"{len(found)} found on {len({f[0] for f in found})} papers.\n")
    print("| Paper | Problem | Who / what |\n|---|---|---|")
    for rid, what, who in found:
        print(f"| {rid} | {what} | {who} |")


if __name__ == "__main__":
    main()
