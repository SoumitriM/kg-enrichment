---
name: fill-gaps
description: Run the full gap-filling pipeline for RIS papers (free databases → researcher agent → verifier agent → 2-source rule → publisher/PDF tie-break → review PDFs → Excel). Use when the user says /fill-gaps, or asks to fill / re-run missing RIS metadata for given RIS ids or the first N papers.
---

# /fill-gaps: fill missing RIS metadata, reproducibly

Arguments: RIS ids (e.g. `46297 46298`) or `--limit N` (first N records of `output/missing_metadata.json`).
Optional `--force` re-runs agent steps even if their output files already exist.

Run the steps **in this order**. Every step reads and writes files under `output/enrichment/`, so the
run can be resumed. Agents run **one after another**, never in parallel. Do not edit any output file by
hand, and do not skip a step.

## 0. Setup

```bash
uv sync --group reports
```

If `output/missing_metadata.json` does not exist, stop and tell the user to run `uv run ris-gaps …` first.
Resolve `--limit N` to the first N `ris_id`s of `output/missing_metadata.json` and use that id list below.

## 1. Free databases (Python)

```bash
uv run ris-fill apis --ids <comma-separated ids>
```

## 2. Researcher agent

Collect the ids whose `output/enrichment/work/<id>.json` has a non-empty `web_gaps` list and that have no
`results/<id>.research.json` yet (or all of them with `--force`). For those ids, in batches of at most 5,
launch the **`metadata-researcher`** agent (Agent tool, `subagent_type: "metadata-researcher"`):

> Process these RIS ids one after another: <ids>. Follow your instructions in
> .claude/agents/metadata-researcher.md exactly. Write only output/enrichment/results/<id>.research.json.

## 3. Check (Python)

```bash
uv run ris-fill check <ids…>
```

Exit code 2 means a research file is invalid. Re-launch the researcher **once** for those ids, quoting the
error lines printed by `check`, then run `check` again. If it is still invalid, stop and report it.

## 4. Verifier agent

For ids with `results/<id>.verify-input.json` and no valid `verify.json`, launch **`metadata-verifier`**
(batches of ≤ 5):

> Process these RIS ids one after another: <ids>. Follow .claude/agents/metadata-verifier.md exactly.
> Read only output/enrichment/results/<id>.verify-input.json; write output/enrichment/results/<id>.verify.json.

Then:

```bash
uv run ris-fill validate-verify <ids…>
```

Re-launch the verifier once for any id that is not `ok`.

## 5. Report and 2-source rule (Python)

```bash
uv run ris-fill report
uv run ris-fill agree <ids…>
```

`agree` writes `output/enrichment/tiebreak/<id>.json` for every paper with values lacking a 2-family majority.

## 6. Publisher/PDF tie-break agent

For ids that have a `tiebreak/<id>.json` and no `results/<id>.vor.json` (or all with `--force`), launch
**`vor-checker`** (batches of ≤ 5):

> Process these RIS ids one after another: <ids>. Follow .claude/agents/vor-checker.md exactly: use only
> the hosts in allowed_publisher_hosts or the paper's own PDF. Write output/enrichment/results/<id>.vor.json.

## 7. Finalize (Python): checks the tie-break, downloads PDFs for review

```bash
uv run --group reports ris-fill finalize <ids…>
```

## 8. Excel

```bash
uv run --group reports python scripts/build_excel.py
```

## 9. Tell the user

- How many values were verified, settled by the publisher page / PDF, and need review (from the
  `finalize` output), and which papers have a downloaded PDF.
- Paths: `heike-tested-papers.xlsx`, `output/enrichment/review_list.csv`, `output/enrichment/review_pdfs/`.
- Any step that failed or was retried.

If the Claude Pro usage limit stops an agent, report which step stopped and that `/fill-gaps <same ids>`
resumes: finished steps are skipped because their output files exist.
