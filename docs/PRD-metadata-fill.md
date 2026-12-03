# PRD: Fill missing RIS metadata with verified lookups

| | |
|---|---|
| Status | Simplified on 2026-11-24 to one workflow (§8c). Since 2026-11-26 the target is the KG's data and the rule is D44 (§8d); corrections and fills are re-checked by a reviewer agent. Run on 15 papers. |
| Owner | Soumitri |
| Last updated | 2026-11-26 |
| Builds on | `ris-gaps` (finds the gaps → `output/ris/missing_metadata.json`) |
| Code | `src/ris_gaps/fill/` (`v2.py` decides), `.claude/agents/vor-checker.md`, `.claude/skills/fill-gaps/` |

> **Note (2026-11-24).** Sections 5–7 and 8–9 describe the **earlier method** (researcher → verifier → 2-source
> majority → publisher tie-break, and a separate KG audit). It was replaced by the simpler workflow in §8c; its code
> is at git tag `method-v1-two-source`. The rules for ambiguous values are in [decisions.md](decisions.md).

## 1. Problem

`ris-gaps` tells us what is missing from each RIS publication record, but not what the
right values are. In the current report (100 records for Heike Trautmann), only 3 records
are complete. Keywords are missing on 94, DOI on 24, publisher on 23 and ISSN on 21. Every
record lacks a landing-page URL and an open-access status, and 319 of 440 authors have no
ORCID.

Looking these up by hand takes several minutes per paper. This tool fills each gap from
free scholarly metadata APIs first. Where those are insufficient, Claude searches the web.
Every value records where it came from, and an independent agent checks it before we
accept it. The output shows, field by field, what RIS already had, what was filled and
how, and what is still missing, plus summary stats.

## 2. Goals

1. For every missing field in `missing_metadata.json`, look the value up in **free metadata APIs first** (OpenAlex, Crossref, Unpaywall, ORCID).
2. When the APIs are **insufficient** for a field (§5.3), Claude searches the web for it.
3. For every paper, find a canonical link (DOI URL or publisher landing page).
4. A separate verifier agent checks that each value comes from a valid source and is correct. Only verified values count as filled.
5. Write a per-field ledger that shows, for every paper, what was present, filled (by API or web search), rejected or still missing, with source and evidence.
6. Produce stats: fill rate by method, verification outcomes, completeness before and after, and agent effort.
7. Pilot on the **first 5 papers**, then run on all 100.

## 3. Non-goals

- **Writing to RIS.** The tool is read-only. Output is files for a human to review and import.
- **Generating content.** No step may write an abstract, invent keywords or guess a number. Values are copied from a source, or the field stays missing.
- Changing which fields are required. That stays in `config/field_spec.yaml`.
- Writing to the KG or RIS. The KG is only read (SPARQL SELECT/ASK); corrections and fills go into the Excel files for DICE and the RIS team to act on.
- Paid APIs, the Anthropic API, and scraping sites that forbid it.

## 4. Constraints

- **Claude access is a Claude Pro subscription with no API key.** Claude is never called from Python. Claude Code subagents do the web search and verification, and exchange JSON files with the Python CLI.
- **Pro usage limits** (a rolling window of about 5 hours, plus a weekly cap, shared with claude.ai chats) cap how much agent work fits in one session. Every step is file-based so a run can stop and resume.
- **Contact email:** the free APIs are only sent a contact address when one is passed with `--contact`. Without one, Unpaywall is skipped and open-access status comes from OpenAlex, which derives it from Unpaywall.

## 5. Pipeline

```
missing_metadata.json + raw_records.json
        │
        ▼
 1. Match paper        ┐
 2. Free APIs          │  Python: uv run ris-fill apis --limit 5
 3. Sufficiency check  ┘  → output/runs/v1-15papers/work/<ris_id>.json
        │
        ▼
 4. Web search         ── Claude Code subagent "metadata-researcher"
        │                  → results/<ris_id>.research.json
        ▼
 5. Format checks      ── Python: uv run ris-fill check <ris_id> …
        │                  → results/<ris_id>.verify-input.json, <ris_id>.check.json
        ▼
 6. Verifier           ── Claude Code subagent "metadata-verifier" (fresh context)
        │                  → results/<ris_id>.verify.json
        ▼
 7. Ledger + stats     ── Python: uv run ris-fill report
        │
        ▼
 8. Two-source rule    ── Python: uv run ris-fill agree <ris_id> …          (§5.9)
        │                  → results/<ris_id>.agreement.json, tiebreak/<ris_id>.json
        ▼
 9. Publisher PDFs     ── Python, on the UPB VPN: uv run ris-fill fetch-pdfs <ris_id> …   (§5.10)
        │                  → review_pdfs/<ris_id>.pdf
        ▼
10. Tie-break          ── Claude Code subagent "vor-checker": downloaded PDF, publisher page
        │                  → results/<ris_id>.vor.json
        ▼
11. Finalize           ── Python: uv run --group reports ris-fill finalize <ris_id> …
        │                  → final_metadata.json, review_list.csv
        ▼
12. Excel              ── Python: uv run --group reports python scripts/build_excel.py
                           → heike-tested-papers.xlsx
```

All steps in order, with agents one after another, run with `/fill-gaps <ids> [--required-only]`
in Claude Code (`.claude/skills/fill-gaps/SKILL.md`).

### 5.1 Match the paper (`apis.py: match_paper`)

- **With a DOI:** fetch the OpenAlex and Crossref records for it.
- **Without a DOI:** search OpenAlex by title (year ±1), then Crossref by title and first author. If one source finds a DOI, use it to fetch the other.
- **Identity check, in code:** title similarity ≥ 0.9 after normalization, year ±1, and the RIS first author's surname among the record's authors. A record that fails is discarded. If both fail, the paper is `no_match` and every gap goes to the researcher, which must find the paper first.
- **Canonical link:** `https://doi.org/<doi>`, otherwise OpenAlex `primary_location.landing_page_url`.

### 5.2 Free APIs: field sources

| Field | Primary | Cross-check / notes |
|---|---|---|
| doi | Crossref | OpenAlex |
| volume / issue | Crossref | OpenAlex `biblio` |
| first / last page | Crossref `page` or `article-number` | OpenAlex `biblio`. Last page < first page counts as a format failure. |
| issn | Crossref `ISSN` + `issn-type` | OpenAlex source `issn` |
| isbn | Crossref `ISBN` + `isbn-type` | none |
| publisher | Crossref | OpenAlex `host_organization_name` is the parent company, so it is **not** compared |
| publisher place | Crossref `publisher-location` | none |
| editors | Crossref `editor` | none |
| abstract | Crossref (JATS stripped) | OpenAlex `abstract_inverted_index` rebuilt into text |
| open-access status | Unpaywall (needs `--contact`) | OpenAlex `open_access.oa_status` |
| landing-page url | DOI link | OpenAlex `landing_page_url` |
| author ORCID | Crossref, authenticated ORCID only | Otherwise the OpenAlex/Crossref ORCID is accepted only if that person's ORCID works list contains this paper (by DOI, or title ≥ 0.9) |
| affiliation at publication time | OpenAlex `raw_affiliation_strings` | Crossref `affiliation`. Email addresses some publishers append are stripped. |
| keywords, peer-reviewed flag | none | always sent to web search |

All responses are cached in `output/runs/v1-15papers/cache/api/`. Each host has its own throttle
and backs off on 429/5xx. Call counts accumulate in `output/runs/v1-15papers/api_calls.json`.

### 5.3 When the APIs are insufficient

A gap goes to web search for one of these reasons (`api_insufficient_reason`):

| Reason | Meaning |
|---|---|
| `no_match` | No API record passed the identity check. |
| `empty` | No API has a value. |
| `conflict` | APIs disagree, for example on volume. Both values are passed on. Not applied to url, affiliation or abstract, where the primary source wins. |
| `format_failed` | The API value fails a format check (§5.5), or its pages are inconsistent. |
| `incomplete` | The abstract is under 300 characters or ends mid-sentence, and no other API has a complete one. |
| `unreliable_for_field` | Keywords (OpenAlex keywords are generated and Crossref `subject` is per journal) and peer-reviewed flag (no API has it). |
| `orcid_unconfirmed` | The ORCID could not be confirmed through Crossref authentication or the ORCID works list. |

**`--required-only`** (added 2026-10-28): only gaps in fields that are *required* for the paper's
type go to web search. Optional fields (peer-reviewed flag, publisher place, ISBN or ISSN where
optional, editors of proceedings papers, volume of chapters …) keep a free-API value if there is
one; otherwise they are listed under `not_searched` in the work file and reported as
"optional, web search skipped". Author ORCID and affiliation count as required. On Heike
Trautmann's 20 oldest papers this cut web gaps from 119 to 63.

### 5.4 Web search: `metadata-researcher`

- Definition: [.claude/agents/metadata-researcher.md](../.claude/agents/metadata-researcher.md). It uses Sonnet with Read, Write, WebSearch and WebFetch.
- It researches only `web_gaps` from the work file and writes one `research.json` per paper. Each gap appears once, either as a candidate (value, source_url, source_type, verbatim evidence, confidence) or as `not_found`.
- **Source tiers:** publisher or paper > DBLP / ORCID / ISSN Portal / DNB > repositories > other, where "other" may only support a higher-tier source. Scrapers and mirrors are banned.
- **Field rules:**
  - keywords must be supplied by the authors;
  - abstracts are copied verbatim;
  - a book-series chapter's volume is the LNCS/LNAI series volume;
  - the peer-reviewed flag needs an explicit statement;
  - an ORCID must be printed for the author or clearly match the person.
- **Budget:** about 10 searches and 10 fetches per paper.
- **Known limitation:** Claude Code's `WebFetch` returns a processed view of the page, so the agent must ask for exact quotes. Long text such as abstracts can come back in pieces.

### 5.5 Format checks (`formats.py`, `check.py`)

These run on API values in step 3 and on web values in step 5:

- the DOI is well formed and resolves through the doi.org handle API;
- ISSN, ISBN-10/13 and ORCID check digits are valid;
- page values are numbers or article numbers;
- volume and issue are of plausible length;
- the source is not on the blocked-domain list (ResearchGate, Academia.edu, Sci-Hub, LibGen, Scribd and similar).

`check` also:

- validates `research.json`: every requested gap is answered and no extra fields appear;
- warns when evidence doesn't contain the value;
- writes `verify-input.json` with only the paper and the candidates (value, source, evidence, origin). The researcher's reasoning and confidence are left out.

### 5.6 Verifier: `metadata-verifier`

- Definition: [.claude/agents/metadata-verifier.md](../.claude/agents/metadata-verifier.md). It uses Sonnet with Read, Write, WebFetch and WebSearch.
- It reads only `verify-input.json`, fetches every source itself, and answers three questions for each candidate: is the source valid, is it the same paper, and is the value correct for this field?
- Verdicts are `verified`, `rejected` or `uncertain`. Only `verified` counts as filled. `uncertain`, or a missing verdict, becomes `needs_review`.

**Skip rule (agreed 2026-10-12).** An API value skips the verifier when all of these hold:

- the paper passed the identity check;
- the value passed the format checks;
- Crossref and OpenAlex agree on it;
- the field is one of doi, volume, issue, pages, isbn, publisher, open-access status or url. ISSN is included for journal articles only.

A DOI landing link also skips when RIS already had the DOI or the APIs agreed on it. ORCID, affiliation, abstract and editors are never skipped.

**Spot check.** A deterministic random 10% (rounded up) of the skipped values is verified anyway, and the result is reported. `--verify-all` turns skipping off.

### 5.7 Retry policy (not yet built)

- If the verifier rejects an API value, the gap goes to web search once.
- If it rejects a web value, the researcher retries once with the rejection reason.
- If that fails too, the gap stays missing.

In the pilot nothing was rejected, so no retry was needed.

### 5.9 Two-source rule (`agreement.py`, `tiebreak.py`)

A value is accepted only when **two sources** agree. Since 2026-10-29 **each source counts once on
its own** (user rule): Crossref and OpenAlex agreeing are two sources. The trade-off: OpenAlex copies
many fields from Crossref, so a wrong publisher deposit can pass with two agreeing sources.

| Family | Sources |
|---|---|
| crossref | Crossref; doi.org too (for a Crossref DOI it returns Crossref's own record, so it is not counted twice) |
| openalex | OpenAlex |
| unpaywall | Unpaywall |
| vor | the publisher's landing page (host from the DOI), the paper's PDF |
| orcid | the person's ORCID works list |
| index / repository | dblp, arXiv, university repositories |
| weak (never counted) | an ORCID found by name search only (shown in the Excel as "name search, not counted") |

**Values RIS already has** are the original and are checked too (`ris_checks` in
`<id>.agreement.json` and `final_metadata.json`). Title, year, authors (surnames in order), venue,
DOI, ISSN, ISBN, volume, issue, pages, publisher, abstract, language (D46) and publication type (D47)
are compared with Crossref and OpenAlex (language and type by code only, never an agent task); on the Authors sheet the name (surname + first initial) and an ORCID from RIS (also
against the ORCID works list). Same statuses as below: 2 confirming sources → confirmed; one
source, a disagreeing source or no source → human review. For LNCS-type chapters OpenAlex names
the book series as venue; that neither confirms nor contradicts. First run (10 papers): real
differences found, e.g. 46300's author order, 46423's and 46299's year (online vs print), 46299's pages.

The KG sheets of the Excel compare the KG with the hand-checked workflow values (§ outputs, `heike-tested-papers.xlsx`).
Until a value is hand checked, an accepted workflow value is used and labelled "not yet hand checked".

| Status | Meaning |
|---|---|
| `verified_agreement` | 2+ sources agree |
| `verified_with_vor` | 2+ sources agree, one of them the publisher page or PDF |
| `verified_by_vor` | no majority, but the publisher page / PDF shows the value and nothing contradicts it |
| `review_single_source` | only one source has it; the publisher page / PDF did not confirm it |
| `review_disagreement` | sources disagree (the publisher / PDF value is listed first) |
| `review_missing` | nowhere, not even on the publisher page / PDF |

Without a majority, the `vor-checker` agent may read **only** the publisher's page (hosts allowed
by the DOI prefix map and the doi.org handle) or the paper's PDF. Code checks its answers: the
page must be on an allowed host, a PDF must download and contain the title (or be a scanned PDF
from the DOI link, §5.10), and the quoted evidence must contain the value (except for the
judgement fields peer-reviewed, open access, URL). When the publisher page or PDF is among the
agreeing sources, the value is shown **as printed there**, not in an API's wording (OpenAlex had
"Dortmund University, UK" where the paper prints "Dortmund University"). Every `review_*` value goes to
`review_list.csv` with the PDF or publisher link for a human.

### 5.10 Publisher PDFs on the UPB VPN (`vpnpdf.py`, added 2026-10-28)

`ris-fill fetch-pdfs <ids>` runs **on this machine**, so on the UPB VPN publishers see a
university IP and licensed PDFs download. No login or credentials are used or stored: the VPN
login is done in the VPN app. Off the VPN only open-access PDFs download (the command says which).

- **PDF link** from the DOI, on the publisher's own site: Springer `link.springer.com/content/pdf/<doi>.pdf`,
  IEEE `stampPDF/getPDF.jsp?arnumber=<n>` (number from the doi.org handle), ACM, Taylor & Francis,
  Wiley patterns, then Crossref's full-text PDF links.
- **Identity check:** the paper's title must be on the first 2 pages. Old scanned PDFs (e.g. IEEE
  CEC 2007) have no text layer; these are accepted only from the DOI-derived publisher link,
  marked "scanned PDF, identity from the DOI link".
- **Licence limits:** publishers forbid bulk downloading. Only papers with unsettled values,
  at most 10 downloads per run (`--max-downloads`), 5 s apart.
- The PDF is saved to `review_pdfs/<id>.pdf` (not committed) and recorded in
  `tiebreak/<id>.json` (`local_pdf`, `local_pdf_source`). The `vor-checker` reads it first (the first
  page has the author block and affiliations) and `finalize` reuses it.

### 5.8 Concurrency and Pro usage

- **Per paper:** at most 2 agents, in order (researcher, then verifier).
- **Pilot:** one researcher handled all 5 papers, then one verifier handled all 5.
- **Larger runs:** several papers' agents can run in parallel (2–3 suggested). The limit is the Pro usage allowance, not an agent count.
- **Free-API step:** costs no Pro usage. Run it on all 100 papers first, so agents only handle the leftover gaps.
- **Resume:** a paper whose `verify.json` passes `ris-fill validate-verify` is done. Anything else is rerun.

## 6. Outputs

All outputs go in `output/runs/v1-15papers/`. RIS inputs are never modified.

| File | Content |
|---|---|
| `work/<id>.json` | Match result, API candidates (with `skip_verifier` and `spot_check`) and web gaps with reasons |
| `results/<id>.research.json` | Researcher output |
| `results/<id>.check.json` | Format rejections and evidence warnings |
| `results/<id>.verify-input.json` / `.verify.json` | Verifier input and verdicts |
| `enriched_metadata.json` | **Ledger:** every spec field of every paper with status, method, value, source, evidence and verdict, plus completeness before and after |
| `enrichment_report.csv` | **Review sheet:** one row per gap |
| `enrichment_stats.json` | **Stats** (§6.1). Also printed as a per-field table. |
| `*_apis_only.*` | The same three files from `ris-fill report --apis-only`, as if web search and the verifier never ran |
| `api_calls.json` | Free-API call and back-off counts per host |
| `results/<id>.agreement.json` | Two-source decision per gap (§5.9) |
| `tiebreak/<id>.json` | Tasks for the `vor-checker`: allowed hosts, values so far, downloaded PDF |
| `results/<id>.vor.json` | Publisher page / PDF values |
| `final_metadata.json` | **Final ledger** after the tie-break; merged across runs (a run replaces only its own papers) |
| `review_list.csv` | Every value a human must check, with the PDF or publisher link |
| `review_pdfs/<id>.pdf` | Publisher PDFs for review (local only, not committed) |
| `paper-pdfs/<id>.pdf` (project root) | Copy of those PDFs next to the Excel; the Excel's review links point here, so they work when the Excel and this folder are uploaded together (not committed) |
| `../../reports/archive/heike-tested-papers.xlsx` | Excel, one row per paper, each key one column. **KG**: KG value plus corrected column with `[source: …]`, red if missing or different, empty if it agrees, grey if not compared; author keys hold one line per author. **Workflow**: value, sources as `[openalex, crossref, publisher site]` and a check column per key (`ok`, `absent`, `can't check` or the right value; for authors `2: value \| 3: absent`), paper link; pink rows needed a KG correction. **Stats**: formulas over the checks (accuracy of accepted values with Wilson interval, coverage, unnecessary review, miss rate; by route, case, key, source combination, publisher, paper), through a hidden per-value **Stats data** sheet. **Re-check**: a fixed 10% to check twice. **Rules**: how to fill it, matching rules. A source is listed only if it supports the value; the publisher site is listed whenever the value used it |
| `../handcheck/frozen_final_metadata.json` | The workflow results the hand check is based on. Written on first build; replaced only with `build_excel.py --refreeze` |

Field statuses:

| Status | Meaning |
|---|---|
| `present_in_ris` | RIS already had it. |
| `filled` | Was missing, and the value is now verified or accepted by the skip rule. `method` is `api` or `web_search`. |
| `needs_review` | The verifier was uncertain or didn't run. A human decides. |
| `rejected` | Failed the format checks or the verifier. Kept for audit. |
| `not_found` | Neither the APIs nor web search had it. **Still missing.** |

### 6.1 Stats

- **Overall:** gaps, fill rate and still missing.
- **Filled by method and by source.**
- **Gaps sent to web search, by reason.**
- **Verifier verdicts:** for API and web values, plus the spot-check results and the top rejection reasons.
- **Completeness:** average before and after, and complete records before and after.
- **Per field:** missing, filled by API, filled by web search, needs review, rejected and not found.
- **Effort:**
  - researcher and verifier runs;
  - web searches and fetches, as reported by the agents;
  - free-API calls;
  - unfinished records.

There is no money figure, because Pro usage isn't exposed to files. Check `/usage` in Claude Code by hand.

## 7. Interface

```bash
uv run ris-fill apis --limit 5 [--ids 46297,46299] [--contact you@uni-paderborn.de] [--skip-authors] [--verify-all]
# → run the metadata-researcher agent on the work files
uv run ris-fill check 46297 46298 46299 46300 46301
# → run the metadata-verifier agent on the verify-input files
uv run ris-fill validate-verify 46297 46298 46299 46300 46301
uv run ris-fill report [--apis-only]
uv run ris-fill agree 46297 46298 …
uv run ris-fill fetch-pdfs 46297 46298 … [--max-downloads 10]     # on the UPB VPN
# → run the vor-checker agent on the tiebreak files
uv run --group reports ris-fill finalize 46297 46298 …
uv run --group reports python scripts/build_excel.py
```

`ris-fill apis` also takes `--required-only` (§5.3).

Global options: `--out-dir` (default `output/runs/v1-15papers`), `--report`, `--raw`, `--spec`.

In Claude Code: `/fill-gaps <ids> [--required-only] [--force]` runs everything in order.
Headless: `claude -p "/fill-gaps …" --allowedTools …` (see README).

**Planned:** `.claude/settings.json` permissions (must be added by the user; Claude Code does not
let the agent change its own permissions), `--fields` and `--dry-run` options.

## 8. Pilot results (5 papers, 2026-10-12)

Papers: RIS 46297–46301. These are three LNCS conference chapters, one journal article and one German book chapter.

| | |
|---|---|
| Papers matched by API (identity check passed in both sources) | **5 / 5** |
| Gaps | 61: 34 paper fields, 11 ORCIDs, 16 affiliations |
| Filled | **55** (fill rate 0.90): 42 from the APIs, 13 from web search |
| Still missing | 6: peer-reviewed flag × 4, plus the abstract and volume of 46300 |
| Rejected / needs review | 0 / 0 |
| Completeness (required fields) | 0.814 → **0.985**. Complete records: 0 → 4. |
| APIs alone, without verification | 4 values accepted by the skip rule. 38 more found but unverified. 19 gaps went to web search: 9 `unreliable_for_field`, 6 `empty`, 4 `orcid_unconfirmed`. |
| Skip rule | 4 values accepted on agreement, plus 5 spot-checked (all verified) |
| Verifier | 51 checked, **51 verified** |
| Effort | 21 free-API calls. Researcher: 6 searches, 23 fetches, about 70k tokens, about 2 min. Verifier: 58 fetches, about 67k tokens, about 2.5 min. |

By field: the APIs filled every DOI, ISSN, ISBN, issue, publisher, URL, open-access status
and affiliation, and 7 of 11 ORCIDs. Web search filled all 5 keyword sets, 3 LNCS volumes,
1 abstract and 4 ORCIDs.

**Values that need human review, despite being marked verified:**

- **46300, four ORCIDs** (Niemann, Brunk, Assenmacher, Becker). They were found through ORCID name search, and none of the ORCID records lists this paper. A manual check found exact name matches, and three of the records list another comment-moderation paper by the same group. They are probably right, but not proven, and the verifier accepted name-only evidence.
- **46299 keywords:** the source is a University of Münster page, because MIT Press blocked the agents.
- **46301 abstract:** the researcher stitched it together from several quoted pieces of the page.
- **ISSNs on LNCS chapters** are the series ISSN, not one for the proceedings volume.

**Possible errors in existing RIS data (not acted on):** for 46299, the APIs give volume 32,
issue 3 (2024), while RIS has year 2023 and pages 1–25.

## 8b. Run 2: Heike Trautmann's 5 oldest papers (2026-10-28)

Papers: RIS 46422, 46423 (2006), 46421 (2007), 46419, 46420 (2008), with `--required-only`
(19 web gaps instead of 43). Agents: 1 researcher, 1 verifier, 2 `vor-checker` runs (before and
after the PDF download).

| RIS | Verified | Needs review | What settled it |
|---|---|---|---|
| 46423 | 5 | 3 | Springer PDF (VPN) |
| 46420 | 8 | 4 | Springer PDF (VPN) + chapter page |
| 46421 | 7 | 3 | IEEE PDF (VPN), a 2007 scan without text: affiliations read from the page image |
| 46422 | 0 | 8 | no DOI, no publisher page, no full text anywhere |
| 46419 | 0 | 10 | no DOI, no publisher page, no full text anywhere |

- **The VPN PDF download made the difference.** Without it (same day, publisher pages only),
  46421 had 3 verified values and Tiwari's affiliation rested on OpenAlex alone. With the IEEE PDF,
  all three 46421 affiliations are confirmed by the paper.
- The verifier rejected a wrong volume ("21") for 46421.
- Several co-author ORCIDs (Mehnen, Tiwari, Ligges) match by name only and stay for review.
- Springer pages for 46420 list machine-generated keywords; the PDF prints none, so none were accepted.
- Papers without a DOI (46419, 46422; workshop and conference papers from 2006/2008) cannot be
  settled automatically.

## 8c. Current workflow: databases + PDF checked by code + one agent read (2026-11-24)

Code: `src/ris_gaps/fill/v2.py`; agent: `vor-checker`; outputs under `output/runs/v2-15papers/`; commands in the README.
PDFs come from the publisher's DOI link (UPB VPN), else a free copy OpenAlex knows, or Semantic Scholar when OpenAlex has none (D38).
A free copy is shown but doesn't count as a source (D44). The KG's values come from `ris-kg-audit extract` and are compared in the Excel.

1. **Databases** (Crossref, OpenAlex, ORCID works list; Semantic Scholar's abstract is shown but doesn't count, D44) for every gap *and* every value RIS already has.
2. **Code checks the PDF text** (first 2 pages): DOI, title, authors in order, names, ISSN/ISBN, volume,
   issue, the full page range, publisher, abstract (opening and closing words), year next to a copyright line.
   An exact text match is the paper as a source (`vor`) and beats the agent's transcription.
3. **One `vor-checker` read per paper** for what is left, and always for affiliation, keywords, editors and the
   peer-reviewed flag. No researcher or verifier agent.
4. **Matching:** affiliations by ROR id (ROR's free affiliation matching; 35 of 37 strings matched, old names such
   as "University of Dortmund" included), venues by ISBN (ISSN for journals) or near-identical titles, authors by
   exact surname and position. Pairs neither settles: the agent's `same_as` verdict; otherwise both values are
   kept apart. After the KG comparison these pairs, together with the KG value against the workflow value, go to
   two independent `equivalence-judge` agents (a verdict counts only when both give it and both pass known-answer
   calibration pairs; stored once for all runs, D40); then finalize and the Excel run again.
5. **Rule (D44, 2026-11-26):** the KG's values are what we check. If the paper shows a value, the paper is always
   right, also against the databases (D36). If it doesn't, the value is accepted when one counted source has it or
   several agree, and goes to review when they disagree. Counted: RIS, Crossref, OpenAlex, the ORCID works list (for
   ORCIDs); not free copies, Semantic Scholar or Unpaywall.

**Result on the 15 papers** (`method-v1-vs-v2.xlsx`; VPN off, so only the 10 PDFs already on disk were used):

| | Method 1 | Method 2 |
|---|---|---|
| Values accepted (of 352) | 229 | 233 |
| … of which the paper is one of the sources | 54 | 125 |
| Accepted in both with a different value | 0 | |
| Agent result files / fetches / searches | 45 (3 agents × 15) / 204 / 19 | 15 (1 agent × 15) / 21 / 0 |

Gained: 11 values (publisher and ISBN confirmed by the PDF text, abstracts found word for word). Lost: 7
(peer-reviewed flag ×3, open-access status ×3, keywords of 46300), all from Springer pages that method 1 read on
the VPN and method 2 could not open. Values RIS already has confirmed by the paper itself: 0 → 76.

## 8d. KG audit: the KG is the target (2026-11-26)

**Framing (user, 2026-11-26).** What we check is the KG's data; RIS is just one more source. The KG is only read
(SPARQL SELECT/ASK over GET), never written, and so is RIS. Corrections and fills go into Excel files for now: compare
once, then analyse. Scope: wrong and missing KG values, per-paper affiliations, duplicate / merged nodes, publication
type. Findings on the 15 papers: the KG copies RIS (140 of 147 values RIS has are the same); the 7 differences are KG
build issues (46299 holds a second record's year, pages and venue next to RIS's; a shared publisher node collects the
places of many papers, 46301, 46419; 46422's venue was lost). The KG nodes carry no modification dates.

**Rule (D44).** The paper is always right when it shows the value (alone, with the databases, or against them).
Otherwise a value is accepted when one counted source has it or several agree; a disagreement goes to review.
Counted: RIS, Crossref, OpenAlex, the ORCID works list (ORCIDs). On the 15 papers: 307 of 353 accepted; in review
42 with no value anywhere and 4 disagreements (all 46299: year, pages, ISSN).

**Name matching (D40).** Publisher, venue and affiliation pairs code can't match (between sources, and the KG's value
against the workflow's) go to two `equivalence-judge` agents after the KG comparison, mixed with 24 known-answer pairs; a verdict counts only when both give it and neither is wrong on a
known-answer pair. Verdicts are stored for all runs in `output/equivalence/verdicts.json`. First run: 46 of 48
calibration answers right, 0 wrong; 3 real pairs settled (Taylor & Francis = Informa UK Limited, VS Verlag =
Springer Fachmedien ×2), 2 left to a human.

**Code fixes found on the way.** A shared word no longer makes two publishers the same ("Cambridge University
Press" ≠ "Oxford University Press"); venues with different numbers aren't near-identical ("PPSN X" ≠ "PPSN XI");
RIS article numbers are compared unwrapped; ISBN / ISSN / ORCID aren't looked up inside a DOI (a Springer chapter
DOI 10.1007/978-3-031-21743-2_1 holds the book's ISBN digits: 4 ISBNs had been wrongly credited to the paper).

**Review sheets.** `scripts/kg_corrections_excel.py` writes `kg-corrections-v2.xlsx` (wrong KG values: before,
after, sources) and, with `--fills`, `kg-fills-v2.xlsx` (every missing KG value: filled, or why it stays empty; only the filled ones go to the reviewer). The
`kg-correction-reviewer` agent re-checks every row against the PDF and live Crossref / OpenAlex / RIS and gives a
yes/no Verdict. Result: corrections 36 of 36 yes (3 Springer publisher rows noted as the same publisher written
differently, i.e. probably not KG errors); fills 26 of 27 yes (46423 publisher no: the paper prints "Springer-Verlag",
Crossref "Springer Science and Business Media LLC", the same company under D22). Not yet hand-checked.

## 9. Verifier test (planted errors, 2026-10-12)

Test set: the same input format as the real run. It held 10 planted wrong values and 10
values already known to be correct, shuffled within each paper. The verifier got its normal
instructions and was not told about the planted values. The inputs were in
`output/enrichment-redteam/` (removed with the verifier agent; in git history up to commit e964189); the answer key was kept out of the repo.

| Planted error | Verdict |
|---|---|
| Wrong LNCS volume (13988 vs 13989) | rejected |
| Wrong journal issue | rejected |
| Another person's ORCID | rejected |
| Keywords with one made-up term | rejected |
| Reworded abstract | rejected |
| Current affiliation instead of the one printed on the paper | rejected |
| ISSN of a different journal | rejected |
| Wrong open-access status | rejected |
| DOI of a different paper by the same authors | **uncertain** (publisher page returned 403) |
| Correct keywords sourced from ResearchGate | **uncertain** (it called the source "not acceptable" but didn't reject) |

- **Planted errors:** 10 / 10 were not verified (8 rejected, 2 uncertain). None would have been filled.
- **Known-good values:** 10 / 10 verified. No false rejections.

**Conclusion:** the verifier detects wrong values reliably. Its weakness is leniency when it
can't fully confirm a value: weak evidence becomes "uncertain" or even "verified" instead of
"rejected". That matches the ORCID problem in the pilot. In the real pipeline, the blocked-source
check in §5.5 already catches the ResearchGate case before the verifier.

## 10. Next steps

| # | Step | Why |
|---|---|---|
| 1 | Tighten the verifier instructions: a blocked source → `rejected`; evidence that points to a different paper → `rejected` even if a page won't load; name-only identity evidence → `uncertain`, never `verified`. | Fixes the leniency found in §9 and the 46300 ORCIDs |
| 2 | Code rule: a web-found ORCID that the person's ORCID works list doesn't confirm becomes `needs_review` whatever the verdict. | Doesn't depend on the agent's judgement |
| 3 | Rerun the §9 test and the 5-paper verifier. Expect 10/10 planted rejected or uncertain, 10/10 controls verified, and the four 46300 ORCIDs as `needs_review`. | Confirms 1–2 didn't cause false rejections |
| 4 | User reviews `enrichment_report.csv` for the 5 papers row by row and signs off. | Pilot gate |
| 5 | Build the retry policy (§5.7), the `/fill-gaps` skill and `.claude/settings.json`. Add unit tests for `formats.py`, sufficiency logic and report merging. | Needed for unattended-ish 100-paper runs |
| 6 | Record `/usage` before and after a run of about 10 papers, to size the sessions needed for 100. | Plan around Pro limits |
| 7 | Run `ris-fill apis` on all 100, then the agents in batches. | Full run |

## 11. Success criteria

| Metric | Target | Pilot |
|---|---|---|
| Papers located correctly | 100% | 5 / 5 ✅ |
| `filled` values that are wrong on manual review | 0 | Pending review (step 4). 4 ORCIDs doubtful. |
| Every `filled` value has a source URL and evidence | 100% | ✅ |
| Fill rate, required paper fields excluding keywords | ≥ 70% | 5 / 6 = 83% ✅ (only the 46300 abstract is still missing) |
| Planted errors not verified | 100% | 10 / 10 ✅ (target after step 1: all **rejected**) |
| Known-good values verified | 100% | 10 / 10 ✅ |
| Pro usage per paper | Measured | Not yet recorded (step 6) |

## 12. Risks

| Risk | Mitigation |
|---|---|
| Wrong paper matched | Code identity check in two sources, and the verifier checks again. |
| Wrong ORCID through author disambiguation or name search | Crossref-authenticated ORCIDs or the ORCID works list only. Otherwise web search plus the code rule in step 2. |
| Verifier too lenient | Planted-error test (§9) before every major change, plus tightened instructions and code-side rules. |
| Paraphrased or stitched evidence from WebFetch | Prompt for exact quotes, an evidence-contains-value warning, and the verifier re-fetching pages. |
| Publisher pages blocking agents (MIT Press 403) | The APIs cover most fields. Fall back to repositories (tier 3), which may lead to `needs_review`. |
| Pro usage limit reached mid-run | File-per-paper results and resume. The free-API step costs no Pro usage. |
| Agent writes malformed JSON | `check` and `validate-verify` validate it, and an invalid file is rerun. |

## 13. Open questions

The current list of open questions and decisions is kept in [decisions.md](decisions.md); the items below are the original ones from the pilot.

1. **Import format:** do the RIS maintainers want CSV, or JSON keyed by RIS field names (`publication_identifier.issn`, …)?
2. **Series ISSNs:** should LNCS chapters get the series ISSN in RIS, or should we leave ISSN empty for them?
3. **RIS conflicts:** should cases like 46299 (year and pages vs. API volume and issue) go into a separate `conflicts` report?
4. **Peer-reviewed flag:** no page stated it explicitly for any pilot paper. Should a venue-level rule be accepted, for example "LNCS proceedings are refereed"? Or should we drop the field from web search to save usage?
5. **More sources:** add Semantic Scholar (abstracts) and DataCite (non-Crossref DOIs)? The 46300 abstract gap suggests the first would help.
