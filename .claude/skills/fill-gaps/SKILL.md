---
name: fill-gaps
description: Fill and check RIS metadata for given papers (free databases → PDF → code checks the PDF → one vor-checker agent read per paper → decide → Excel, with the UPB KG compared in the Excel). Use when the user says /fill-gaps, or asks to fill, check or re-run RIS metadata for given RIS ids or the first N papers.
---

# /fill-gaps: fill and check RIS metadata against the paper

Arguments: RIS ids (e.g. `46297 46298`) or `--limit N` (first N records of `output/missing_metadata.json`).
Optional `--force` re-runs the agent even if its output exists. Optional `--required-only` leaves optional
fields the databases can't fill.

Run the steps **in this order**. Every step reads and writes files, so a run can be resumed. Never edit
output files by hand. The rules for ambiguous values are in `docs/decisions.md`.

## 0. Setup

```bash
uv sync --group reports
```

If `output/missing_metadata.json` does not exist, stop and tell the user to run `uv run ris-gaps …` first.
Resolve `--limit N` to the first N `ris_id`s of `output/missing_metadata.json`.

## 1. Databases (Python, free)

```bash
uv run ris-fill apis --ids <comma-separated ids> [--required-only]
```

## 2. PDFs (Python, free)

```bash
uv run --group reports ris-fill fetch-pdfs <ids…>
```

If it prints "UPB network / VPN: NO", tell the user that only free copies will download and that turning on
the UPB VPN gets the publishers' PDFs (no credentials; never ask for them). Continue either way. A PDF the user
saved by hand as `output/enrichment-v2/review_pdfs/<id>.pdf` is used too (its title is checked).

## 3. Code checks the PDF, writes the agent's tasks (Python, free)

```bash
uv run --group reports ris-fill prepare <ids…>
```

## 4. vor-checker agent (one read per paper)

For ids with `output/enrichment-v2/tiebreak/<id>.json` and no `output/enrichment-v2/results/<id>.vor.json`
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
uv run --group reports python scripts/build_excel.py --final output/enrichment-v2/final_metadata.json --out heike-tested-papers-v2.xlsx
```

Never write to `heike-tested-papers.xlsx` (the hand-check workbook of the earlier method); `--final` refuses to.

## 8. Tell the user

- From the `finalize` output: values accepted, settled by the paper, and in review; which papers had a PDF.
- The paths `heike-tested-papers-v2.xlsx` and `output/enrichment-v2/final_metadata.json`.
- Any step that failed or was retried, and papers without a PDF (they need the VPN or a PDF saved by hand).

If the Claude Pro usage limit stops the agent, report which batch stopped and that `/fill-gaps <same ids>`
resumes: papers that already have a vor.json are skipped.
