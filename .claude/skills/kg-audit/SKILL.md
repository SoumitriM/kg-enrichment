---
name: kg-audit
description: Audit UPB knowledge-graph metadata for a person's oldest papers against the version of record (KG via SPARQL → Crossref/OpenAlex → researcher agent → compare → verifier agent → report → Excel). Use when the user says /kg-audit or asks to check / re-run the KG audit for a person.
---

# /kg-audit: check the UPB knowledge graph against the published papers

Arguments: `--orcid <ORCID>` (default `0000-0002-9788-8282`, Heike Trautmann) and `--oldest N` (default 10).
Optional `--force` re-runs agent steps even if their output files exist.

Steps run **in this order**, agents **one after another**. All files are under `output/kg-audit/`.
Never edit output files by hand.

## 0. Setup and VPN check

```bash
uv sync --group reports
curl -s -m 15 -o /dev/null -w "%{http_code}\n" -G http://upbkg.data.dice-research.org/sparql --data-urlencode 'query=ASK {}'
```

If this does not print `200`, stop: the KG is only reachable from the UPB network or VPN. Ask the user to
connect and run `/kg-audit` again.

## 1. KG, databases, research tasks (Python)

```bash
uv run ris-kg-audit extract --orcid <ORCID> --oldest <N>
uv run ris-kg-audit apis
uv run ris-kg-audit tasks
```

The paper ids are the `id` values in `output/kg-audit/selection.json`.

## 2. Researcher agent

For ids without `truth_web/<id>.json` (or all with `--force`), in batches of at most 5, launch
**`kg-audit-researcher`** (Agent tool, `subagent_type: "kg-audit-researcher"`):

> Process these ids one after another: <ids>. Follow .claude/agents/kg-audit-researcher.md exactly.
> Read output/kg-audit/tasks/<id>.json; write only output/kg-audit/truth_web/<id>.json.

## 3. Claims (Python)

```bash
uv run ris-kg-audit claims
```

## 4. Verifier agent

For ids whose `claims/<id>.json` has at least one claim and no `verdicts/<id>.json`, launch
**`kg-audit-verifier`** (batches of ≤ 5):

> Process these ids one after another: <ids>. Follow .claude/agents/kg-audit-verifier.md exactly.
> Read only output/kg-audit/claims/<id>.json; write output/kg-audit/verdicts/<id>.json.

Check that every claim id has a verdict. Re-launch once for any file that is missing or incomplete.

## 5. Report and Excel

```bash
uv run ris-kg-audit report
uv run --group reports python scripts/build_excel.py
```

The KG sheets compare the KG with the hand-checked workflow values, so a paper needs `/fill-gaps` too. KG values
with no workflow value show as "not compared".

## 6. Tell the user

Confirmed errors by type, values missing in the KG that were found, claims rejected or left uncertain,
and the paths `output/kg-audit/audit_report.csv` and `heike-tested-papers.xlsx`. Mention any papers where
publisher pages blocked the agents (truth then rests on Crossref/OpenAlex).
