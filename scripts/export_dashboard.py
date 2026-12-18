"""Four sets for the dashboard: Heike Trautmann's 156 papers with / without PDF text, and all samples of other RIS
records together (stratified 20, stratified 100, 2024-2026 30) with / without PDF text; plus the judges and paper counts.
A sample set adds up each method's cell counts over the three runs and works the scores out from the sums.
Usage: uv run --group reports python scripts/export_dashboard.py <heike run> <out dir> <sample run>:<raw_records.json>:<label> ..."""
import json, re, sys
from collections import Counter
from pathlib import Path
run, out = Path(sys.argv[1]), Path(sys.argv[2])
samples = [(Path(a.split(":")[0]), Path(a.split(":")[1]), a.split(":")[2]) for a in sys.argv[3:]]
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from component_stats import scores  # noqa: E402


def combined(parts):
    """{method: {column: scores}} summed over several runs' {method: {column: scores}}."""
    sums = {}
    for p in parts:
        for m, cols in p.items():
            if not isinstance(cols, dict) or m in ("openalex_cant_check_wrong", "openalex_wrong_paper_cells", "judges"):
                continue
            m = "Workflow, no PDF, no agent" if m.startswith("Workflow") else m
            for c, s in cols.items():
                if not isinstance(s, dict) or "tp" not in s:
                    continue
                k = sums.setdefault(m, {}).setdefault(c, Counter())
                for f in ("tp", "fp", "fn", "tn", "unverified"):
                    k[f] += s.get(f, 0)
                k["cells"] += s["n"]
    return {m: {c: scores(k) for c, k in cols.items()} for m, cols in sums.items()}
NAMES = {"abstract": "Abstract", "affiliation at time of publication": "Affiliation", "authors": "Authors (list)",
         "doi": "DOI", "editors": "Editors", "edition": "Edition", "first page (or article number)": "First page", "isbn": "ISBN",
         "issn": "ISSN", "issue": "Issue", "keywords": "Keywords", "last page (or article number)": "Last page",
         "name": "Author name", "number of pages": "Number of pages", "open-access status": "Open-access status",
         "orcid": "ORCID", "publisher": "Publisher", "publisher place": "Publisher place", "title": "Title",
         "venue (journal / proceedings / book title)": "Venue", "volume": "Volume", "year": "Year", "ALL": "All columns"}
pct = lambda s: None if not s or s.startswith("n/a") else float(re.match(r"[-\d.]+", s).group())
def rows_of(group, stats):
    for method, cols in stats.items():
        if not isinstance(cols, dict) or method == "openalex_cant_check_wrong":
            continue
        for col, s in cols.items():
            yield {"group": group, "method": "Workflow (all accepted)" if method.startswith(("Workflow", "All accepted")) else method,
                   "column": NAMES.get(col, col), "cells": s["n"], "right": s["tp"], "wrong": s["fp"],
                   "missed": s["fn"] - s["fp"], "correctly_empty": s["tn"], "unverified": s.get("unverified", 0), "given": s["tp"] + s["fp"] + s.get("unverified", 0),
                   "precision": pct(s["precision"]), "recall": pct(s["recall"]), "accuracy": pct(s["accuracy"])}
cs = json.loads((run / "component_stats.json").read_text())
ns = json.loads((run / "nopdf_stats_without-pdf.json").read_text())
rows = list(rows_of("With PDF text", cs["side_by_side_same_cells"])) + list(rows_of("Without PDF text", ns["stats"]))
sruns = [(r, json.loads((r / "component_stats_subset.json").read_text())["side_by_side_same_cells"],
          json.loads((r / "nopdf_stats_without-pdf.json").read_text())) for r, _, _ in samples]
scs = combined([c for _, c, _ in sruns])
sns = combined([n["stats"] for _, _, n in sruns])
rows += list(rows_of("Sample: with PDF text", scs)) + list(rows_of("Sample: without PDF text", sns))
code = Path(__file__).read_text(encoding="utf-8")
meta = lambda inp: [{"label": "scripts/export_dashboard.py", "value": code, "type": "code", "lang": "python"}, {"label": "Input", "value": inp}]
(out / "allstats.json").write_text(json.dumps({"rows": rows, "meta": meta(
    "output/runs/v2-15papers/component_stats.json and nopdf_stats_without-pdf.json (all 156 papers); component_stats_subset.json and nopdf_stats_without-pdf.json of output/runs/sample20, sample100 and sample_years (all samples, added up)")}, ensure_ascii=False, indent=1))
judges = []
for k, v in cs["judges"].items():
    who = "Judge A" if "judge A vs the" in k else "Judge B" if "judge B vs the" in k else "A vs B"
    for f, s in v.items():
        f = NAMES.get(f, f)
        judges.append({"judge": who, "column": f, "pairs": s["pairs"], "both_answered": s["both answered"],
                       "agreement": pct(s["agree"]), "a_unsure": s["A unsure"], "b_unsure": s["B unsure"]} if who == "A vs B" else
                      {"judge": who, "column": f, "pairs": s["n"] + s.get("unsure", 0), "right": s["tp"] + s["tn"],
                       "wrong": s["fp"] + s["fn"], "unsure": s.get("unsure", 0), "accuracy": pct(s["accuracy"])})
(out / "judges.json").write_text(json.dumps({"rows": judges, "meta": meta("output/runs/v2-15papers/component_stats.json")}, ensure_ascii=False, indent=1))
n_with = len({p.stem for p in (run / "blind_read").glob("*.json") if re.fullmatch(r"\d+", p.stem)})
cov = [{"set": "All analysed", "papers": len(json.loads((run / "final_metadata.json").read_text())), "cells": None,
        "where": "every RIS record of Heike Trautmann"},
       {"set": "With PDF text", "papers": n_with, "cells": cs["side_by_side_same_cells"]["All accepted (workflow)"]["ALL"]["n"],
        "where": "table 1 (ground truth: what the paper prints)"},
       {"set": "Without PDF text", "papers": len(ns["papers"]), "cells": ns["stats"]["Workflow, no PDF, no agent"]["ALL"]["n"],
        "where": "table 2 (ground truth: the publisher's record or agreeing sources)"}]
ours = {str((p["ris_checks"].get("doi") or p["decisions"].get("doi") or {}).get("value") or "").lower().split("doi.org/")[-1]
        for p in json.loads((run / "final_metadata.json").read_text())} - {""}
hosted_ids = set()
for f in (run / "cache" / "api").glob("*.json"):
    x = json.loads(f.read_text()); b = x.get("body")
    if "api.openalex.org/works/" in x.get("url", "") and isinstance(b, dict) and (b.get("has_content") or {}).get("pdf") \
            and (b.get("doi") or "").lower().split("doi.org/")[-1] in ours:
        hosted_ids.add((b.get("doi") or "").lower())  # one per paper
used = sum(1 for f in (run / "review_pdfs").glob("*.json") if "content.openalex.org" in json.loads(f.read_text()).get("local_pdf_source", ""))
cov.append({"set": "OpenAlex hosts a PDF", "papers": len(hosted_ids), "share": round(100 * len(hosted_ids) / cov[0]["papers"], 1),
            "cells": None, "where": f"content.openalex.org; used for {used} papers that had no other PDF (as a free copy)"})
n_pdf = lambda r: len({p.stem for p in (r / "blind_read").glob("*.json") if re.fullmatch(r"\d+", p.stem)})
for r, raw_file, label in samples:
    np_ = len(json.loads(raw_file.read_text()))
    cov.append({"set": f"Sample: {label}", "papers": np_, "cells": None, "where": f"{n_pdf(r)} with PDF text, {np_ - n_pdf(r)} without"})
cov += [{"set": "Sample: all", "papers": sum(len(json.loads(f.read_text())) for _, f, _ in samples), "cells": None,
         "where": "the samples above together; none of Heike Trautmann's or Christoph Ehland's records"},
        {"set": "Sample: with PDF text", "papers": sum(n_pdf(r) for r, _, _ in samples),
         "cells": scs["All accepted (workflow)"]["ALL"]["n"], "where": "sample table 1"},
        {"set": "Sample: without PDF text", "papers": sum(len(n["papers"]) for _, _, n in sruns),
         "cells": sns["Workflow, no PDF, no agent"]["ALL"]["n"], "where": "sample table 2"}]
(out / "coverage.json").write_text(json.dumps({"rows": cov, "meta": meta("output/runs/v2-15papers")}, ensure_ascii=False, indent=1))
print(len(rows), len(judges), [(c["set"], c["papers"], c["cells"]) for c in cov])
