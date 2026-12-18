---
name: fill-gaps
description: Fill and check RIS metadata for given papers (free databases → PDF → code checks the PDF → one vor-checker agent read per paper → decide → Excel, with the UPB KG compared in the Excel). Use when the user says /fill-gaps, or asks to fill, check or re-run RIS metadata for given RIS ids or the first N papers.
---

# /fill-gaps: fill and check RIS metadata against the paper

Arguments: RIS ids (e.g. `46297 46298`) or `--limit N` (first N records of `output/ris/missing_metadata.json`).
Optional `--force` re-runs the agent even if its output exists. Optional `--required-only` leaves optional
fields the databases can't fill.

Run the steps **in this order**. Every step reads and writes files, so a run can be resumed. Never edit
output files by hand. The rules for ambiguous values are in `docs/decisions.md`.

## 0. Setup

```bash
uv sync --group reports
```

If `output/ris/missing_metadata.json` does not exist, stop and tell the user to run `uv run ris-gaps …` first.
Resolve `--limit N` to the first N `ris_id`s of `output/ris/missing_metadata.json`.

## 1. Databases (Python, free)

```bash
uv run ris-fill apis --ids <comma-separated ids> [--required-only]
```

For Springer papers (DOI 10.1007/…) `prepare` also reads Springer Nature's Meta API if `SPRINGER_META_KEY` is in
`.env` (D52): keywords, abstract, book/journal title, ISBN, editors, year, publisher. Without the publisher's PDF it
stands in for the paper; with it, it is one more source. Never print or log the key.

## 2. PDFs (Python, free)

```bash
uv run --group reports ris-fill fetch-pdfs <ids…>
```

The `apis` step also asks Scopus for author affiliations (same key, D65; Scopus confirms, never overrules). Elsevier PDFs (DOI 10.1016/…) come from Elsevier's article API with `ELSEVIER_API_KEY` from `.env` (D63), on the VPN only. Never print or log the key.

If it prints "UPB network / VPN: NO", tell the user that only free copies will download and that turning on
the UPB VPN gets the publishers' PDFs (no credentials; never ask for them). Continue either way. A PDF the user
saved by hand as `output/runs/v2-15papers/review_pdfs/<id>.pdf` is used too (its title is checked).

## 3. Code checks the PDF, writes the agent's tasks (Python, free)

```bash
uv run --group reports ris-fill prepare <ids…>
```

## 4. vor-checker agent (one read per paper)

For ids with `output/runs/v2-15papers/tiebreak/<id>.json` and no `output/runs/v2-15papers/results/<id>.vor.json`
(or all with `--force`), in batches of at most 5, one batch after another, launch **`vor-checker`**
(Agent tool, `subagent_type: "vor-checker"`):

> Process these RIS ids one after another: <ids>. Follow .claude/agents/vor-checker.md exactly.

Then check that every task key of each tiebreak file appears once in the vor.json (`values` or `not_found`).
Re-launch once for a paper whose file is missing or incomplete.

## 5. Decide (Python)

```bash
uv run --group reports ris-fill finalize <ids…>
```

## 6. KG values (Python, UPB VPN only)

```bash
curl -s -m 15 -o /dev/null -w "%{http_code}\n" -G http://upbkg.data.dice-research.org/sparql --data-urlencode 'query=ASK {}'
uv run ris-kg-audit extract --ids <comma-separated ids>     # only if it printed 200
```

If the KG doesn't answer, skip this step: the Excel's KG sheet then shows only papers extracted earlier.

## 7. Excel

```bash
uv run --group reports python scripts/build_excel.py --final output/runs/v2-15papers/final_metadata.json --out reports/heike-tested-papers-v2.xlsx
```

Never write to `reports/archive/heike-tested-papers.xlsx` (the hand-check workbook of the earlier method); `--final` refuses to.

## 7a. Equivalence judges (only if build_excel.py printed "name pairs for the judges")

Steps 1–5 only gather: names written differently stay apart. `build_excel.py --final` then writes
`output/equivalence/pending.json` with the pairs code can't match, both between sources and between the KG's value and
the workflow's value.

Launch **two** `equivalence-judge` agents at the same time (Agent tool, `subagent_type: "equivalence-judge"`), one
with the prompt "You are judge a. Follow .claude/agents/equivalence-judge.md exactly." and one with "judge b".
(If the agent type isn't registered yet, use `general-purpose` with `model: "haiku"` and the same instruction file,
Read/Write only.) Then:

```bash
uv run ris-fill judge-merge                          # stores the verdicts both judges give (D40)
uv run --group reports ris-fill finalize <ids…>      # decide again with the verdicts
uv run --group reports python scripts/build_excel.py --final output/runs/v2-15papers/final_metadata.json --out reports/heike-tested-papers-v2.xlsx
```

If `judge-merge` prints "gate failed", a judge was wrong on a known-answer pair: nothing is stored, the pairs stay
with a human. Report the failing pairs to the user; don't re-run the judges until the user decides.

## 7b. KG review sheets and reviewer

```bash
uv run --group reports python scripts/kg_corrections_excel.py           # reports/kg-corrections-v2.xlsx + output/review/corrections/<id>.input.json
uv run --group reports python scripts/kg_corrections_excel.py --fills   # reports/kg-fills-v2.xlsx + output/review/fills/ (filled) and output/review/empty/ (why a value stays empty)
```

For the papers with an input file and no `<id>.review.json`, launch `kg-correction-reviewer` agents (Agent tool,
`subagent_type: "kg-correction-reviewer"`), at most 5 papers each, in parallel:

> Working directory: <repo>. <dir> is output/review/corrections (or output/review/fills, or output/review/empty). Follow your instructions
> exactly. Process these RIS ids one after another: <ids>.

Then run both commands again: they fill the Verdict and Reviewer note columns. Check every "no" yourself before
reporting it: it can be a reviewer slip (a source it didn't check) or a real workflow error.

## 8. Tell the user

- From the review sheets: yes / no counts, and each "no" with its cause.
- From `judge-merge`: calibration result, and pairs judged same / different / left to a human.
- From the `finalize` output: values accepted, settled by the paper, and in review; which papers had a PDF.
- The paths `reports/heike-tested-papers-v2.xlsx` and `output/runs/v2-15papers/final_metadata.json`.
- Any step that failed or was retried, and papers without a PDF (they need the VPN or a PDF saved by hand).

If the Claude Pro usage limit stops the agent, report which batch stopped and that `/fill-gaps <same ids>`
resumes: papers that already have a vor.json are skipped.
