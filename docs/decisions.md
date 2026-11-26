# Decisions: ambiguous cases and how we handle them

Metadata is often ambiguous: the same paper can have two correct-looking years, two ISSNs or two publisher
names. This file lists each case, with real examples, and what was decided. **Open** questions need a decision
before the next run; **decided** ones say when and by whom. When a decision changes the code, the code and the
PRD ([PRD-metadata-fill.md](PRD-metadata-fill.md)) are updated in the same change.
A summary for review with the supervisor: [ambiguities-for-review.md](ambiguities-for-review.md).

Last updated: 2026-11-24

## Open

### O10. Papers whose PDF can't be downloaded

Run with the UPB VPN on (2026-11-24): 10 of 15 PDFs downloaded from the publishers. No PDF for 46299 (MIT Press) and
46417 (Taylor & Francis), which refuse scripted downloads even on the VPN; 46416 (no known PDF link); and 46419 and
46422 (no DOI). These 5 papers account for most values still in review.
- **Suggested:** save their PDFs by hand as `output/enrichment-v2/review_pdfs/<id>.pdf`, then re-run `prepare`,
  the agent for those papers, and `finalize`.

**Decision:** _open_

### O18. Publication type

RIS `conference` becomes "Sonstiger Publikationstyp" in the KG for every conference paper.
- **Suggested:** report it once to DICE as a mapping issue (one new KG label, e.g. "Konferenzbeitrag", fixes all
  conference papers), with the number of affected papers, and leave it out of the per-paper statistics.

**Decision:** _open_

## Decided

| # | Decision | When, who |
|---|---|---|
| D1 | **Truth = the paper or its publisher page** (version of record). Then Crossref for bibliographic fields; OpenAlex and other pages only as a flagged fallback. Every value keeps its source URL. | 2026-10-19, user |
| D2 | **Each source counts once**: Crossref, OpenAlex, Unpaywall, ORCID works list, the paper / publisher page, dblp. doi.org returns Crossref's record, so it counts as Crossref. Accepted trade-off: OpenAlex copies much from Crossref. | 2026-10-29, user (doi.org: Claude, not objected) |
| D3 | **A missing value needs 2 agreeing sources.** Exception: the paper / publisher page alone may settle it if nothing contradicts it. | 2026-10-27 / 10-29, user |
| D4 | **A value RIS already has needs 2 confirming sources**; the paper alone is one source, so that goes to review. | 2026-10-29, user; code fixed 2026-11-24 |
| D5 | **Sources disagree, or only one source → human review.** Also for KG corrections in the Excel. Method 2 applies this even when 2 sources outvote the paper (method 1 let the majority win). | 2026-10-29, user; method 2 2026-11-24 |
| D6 | **An ORCID found only by name search is "weak"**: shown, never counted. | 2026-10-29 |
| D7 | **Affiliation = the one printed for this author on this paper**, never the current one. | PRD, 2026-10-12 |
| D8 | **Keywords = author keywords only** (on the paper or publisher page). Machine keywords (Springer page lists, IEEE/INSPEC terms, OpenAlex topics) don't count. | PRD, 2026-10-12 |
| D9 | **Volume of a book-series chapter = the series volume** (e.g. LNCS 5199). | PRD, 2026-10-12 |
| D10 | **Publisher PDFs only via the UPB VPN** (university IP). No credentials stored anywhere, at most 10 PDFs per run, 5 s apart, never committed. | 2026-10-28, user |
| D11 | **`--required-only`**: web search only for required fields; optional fields keep free-database values. | 2026-10-28 |
| D12 | **Every corrected value in the Excel names its source**; the docs are updated with every change. | 2026-10-28, user |
| D13 | **Method 2** (branch `method-v2-api-then-publisher`): databases first, then code checks the PDF text, then one agent read per paper. The paper is always read for affiliation, keywords, editors and the peer-reviewed flag. | 2026-11-24, user |
| D14 | **An exact text match in the PDF beats the agent's retyped copy** of the same text. | 2026-11-24, Claude (code) |
| D15 | **Matching is done by code where possible**: affiliations by ROR id (35 of 37 strings matched), authors by exact surname and position, identifiers exactly. The agent gives a same/different verdict only for pairs code can't settle. | 2026-11-24, user |
| D16 | **Venues are matched by ISBN** (or ISSN for journals only, since the LNCS series ISSN is shared) or near-identical titles. A title merely contained in another no longer counts. | 2026-11-24, user (with D15) |
| D17 | **Page numbers are confirmed from the PDF only as the full range** ("825–836"), not as single numbers. | 2026-11-24, Claude (code) |
| D18 | The existing hand-check Excel `heike-tested-papers.xlsx` stays unchanged; method-2 results go to `heike-tested-papers-v2.xlsx`. | 2026-11-24, user |
| D19 | **Year = the print / issue year**: the year in the journal's citation line ("Metrika (2006) 63"), Crossref `published-print` (`issued` only if there is no print date). OpenAlex counts only if Crossref's print and online years are the same. The PDF check reads the citation line, not "© 2005" / "Published online". Evidence below. | 2026-11-24, user |
| D20 | **Venue = the full journal / proceedings / book title**, never the series name ("Lecture Notes in Computer Science") or an abbreviation ("EMO 2023"). Same venue if the ISBN matches (ISSN for journals) or the titles are near-identical; otherwise the agent, which reads the paper anyway, says same or different (`same_as`). Crossref's series entry and OpenAlex's name don't count for proceedings. Evidence below. | 2026-11-24, Claude from the data (user asked); kept simple on the user's request |
| D21 | **ISSN / ISBN: any identifier of the same journal or book is correct**, print or electronic. To fill a gap, use RIS's habit: the print ISSN for journals, the electronic ISBN for books. No series ISSN for chapters (replaces old question O8). *Not in code yet:* a RIS print ISSN where Crossref lists only the electronic one (46299) still goes to review. Evidence below. | 2026-11-24, Claude from the data (user asked) |
| D22 | **Publisher = as Crossref / the paper names it.** A short form ("Springer"), an expanded abbreviation ("Association for Computing Machinery" = "ACM"), a Springer rename and an imprint of the same company (VS Verlag = Springer Fachmedien) count as the same publisher; a different company is a disagreement. Code accepts the same name or a short form; anything else the agent judges (`same_as`). OpenAlex (parent company) doesn't count. Evidence below. | 2026-11-24, Claude from the data (user asked); kept simple on the user's request |
| D23 | **One simple workflow**: databases → PDF → code checks the PDF → one `vor-checker` read per paper → decide → Excel (the KG compared in the Excel). Removed: the researcher and verifier agents, the 2-source majority tie-break, and the separate KG audit with its own two agents. Old code at git tag `method-v1-two-source`. | 2026-11-24, user |
| D24 | **Abstract: similarity ≥ 0.8 = the same abstract**, and RIS's stays (typos like "XSGA-II", hyphenation). **Below 0.8 the paper's abstract replaces RIS's.** The paper decides the abstract, so the paper alone confirms RIS's (an exception to D4: databases often have no abstract). | 2026-11-24, user (replaces O2); the exception to D4 is Claude's reading |
| D25 | **Peer-reviewed flag: skipped where it is optional**, which is every type in config/field_spec.yaml, so it isn't looked up. | 2026-11-24, user (replaces O6) |
| D26 | **Open-access status: OpenAlex alone is accepted** for now (status "one source, by rule"). | 2026-11-24, user (replaces O7) |
| D27 | **No DOI anywhere: the DOI stays empty**, and an empty KG DOI counts as correct. | 2026-11-24, user (replaces O9) |
| D28 | **Affiliation is stored per paper**: the one printed for that author on that paper (from the paper, OpenAlex raw strings and Crossref; the paper decides). The KG's one-per-person affiliation is reported as a KG design issue. | 2026-11-24, user (replaces O13) |
| D29 | **"Correctly empty"**: if the paper was read and doesn't print a value (e.g. no author keywords), an empty KG value counts as correct, not missing. Applies to keywords, abstract, volume and issue; not to editors or publisher place, which a chapter doesn't print (the book's front matter does). | 2026-11-24, user accepted Claude's suggestion (replaces O11); to confirm with supervisor |
| D30 | **An invalid ISSN is fixed by deleting it** (e.g. "54087700", cut from an ISBN); chapters get no series ISSN (D21). | 2026-11-24, as D29 (replaces O12) |
| D31 | **A proceedings ISBN printed on a conference paper is its ISBN** (e.g. IEEE's "978-1-4244-2959-2/09 $25.00 © 2009 IEEE"); ISBN-10 counts too. | 2026-11-24, as D29 (replaces O14) |
| D32 | **Initials-only names are "KG incomplete"** ("Weihs, C"): the correction is the full name printed on the paper. | 2026-11-24, as D29 (replaces O15) |
| D33 | **Author order: the paper's order is right.** A different order in RIS is a RIS error; the KG stores no order. | 2026-11-24, as D29 (replaces O16) |
| D34 | **Duplicate KG nodes count as KG errors** (e.g. 5 editors stored as 8 nodes), separately from wrong values. | 2026-11-24, as D29 (replaces O17) |
| D35 | **Venue = the title of the book the chapter is in**; where the paper and Crossref disagree (46300), a human checks it. | 2026-11-24, as D29 (replaces O19) |
| D36 | **The paper vetoes disagreements.** Sources disagree and the paper (PDF / publisher page) shows a value: the paper's value is accepted (status "paper decides"). For a value RIS already has: if the paper confirms it, a disagreeing database doesn't send it to review; if the paper prints another value, that value replaces RIS's. Disagreements where the paper says nothing stay in review. E.g. 63053: RIS 2025, Crossref print date and the paper 2026 → 2026. | 2026-11-24, user (refines D5) |
| D37 | **A RIS value contradicted by 2+ agreeing sources is wrong**, and their value is the correction, when fewer sources confirm RIS's value and the paper says nothing (D36 comes first). E.g. 46299 pages: RIS 1–25, Crossref and OpenAlex 211–216 → 211–216. A tie stays in review. | 2026-11-24, user |
| D38 | **No paper: the databases decide; Semantic Scholar is a last resort.** N3 (the paper decides the affiliation) applies only when the paper is available; without it, Crossref + OpenAlex agreeing settle an affiliation (Crossref's comes from the publisher; OpenAlex may copy it, so a disagreement still goes to review). Semantic Scholar counts as a source only when nothing else has the value: an abstract no other database has, and a free PDF link when OpenAlex knows no free copy. Measured on the 19 ACM / MIT Press / T&F papers whose PDF is blocked: Crossref has affiliations for all authors on 19, Semantic Scholar an abstract on 7 and a free PDF on 4. | 2026-11-25, user |
| D39 | **A free copy needs a database to agree.** A preprint or accepted manuscript (from OpenAlex or Semantic Scholar) is its own source, not the paper: it counts only for authors, affiliations, abstract and keywords, and only when Crossref or OpenAlex gives the same value. Alone, or with only ORCID, it is one source (review); it never vetoes (D36 is for the publisher's PDF and page only). E.g. 63633: 17 affiliations from a free copy, none in Crossref or OpenAlex → review (were accepted). | 2026-11-25, user (refines D36) |

### Evidence for D19–D22

Measured on 2026-11-24 over all 156 RIS records of Heike Trautmann (150 found in Crossref or OpenAlex).

**Year (D19).** RIS = Crossref print year on 125 of 134 papers (93%), = online year on 72 of 83 (87%),
= OpenAlex on 128 of 148 (86%). Where print and online years differ (8 papers), RIS has the print year 7 times
(46316, 46337, 46355, 46371, 46417, 46423, 52532) and the online year once (46308). 46299 (RIS 2023, Crossref 2024)
has no separate online date, so it needs the paper itself.

**Venue (D20).** 136 papers have a venue in both RIS and Crossref.
Journals (39): 32 same title, 4 one contains the other, 3 different wording; OpenAlex's name = RIS for 33.
Proceedings / books (97): 49 same title (in 26 of them Crossref lists the series first and RIS has the second
item, the book title), 26 one contains the other (RIS adds e.g. "11th International Conference …"), 21 different
wording ("Proceedings of the IEEE Congress on …" vs "2020 IEEE Congress on …"), 1 abbreviation ("NEO 15");
OpenAlex's name = RIS for only 10 of 94, because it names the series.

**ISSN / ISBN (D21).** Journals with an ISSN in both (9): RIS holds the print ISSN 6 times, the electronic one once,
both once, and once (46299) a print ISSN that Crossref doesn't list. Only 1 non-journal record has an ISSN in RIS.
ISBNs in both (34): RIS holds the electronic ISBN 24 times, the print one 8 times, both once, one not in Crossref.

**Publisher (D22).** 76 papers have a publisher in both. RIS = Crossref 45 times, a short form 17 times ("Springer"
vs "Springer International Publishing"), the same first word twice ("Springer-Verlag" vs "Springer Berlin
Heidelberg"), a different name 12 times (mostly "Association for Computing Machinery" vs "ACM", and VS Verlag vs
Springer Fachmedien). OpenAlex's publisher = RIS for 9 of 72.
