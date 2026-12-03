# Ambiguous metadata: decisions to review

**Context.** We check the metadata of Heike Trautmann's papers in RIS and in the UPB knowledge graph (KG) against
the papers themselves. For each value the workflow uses Crossref, OpenAlex, the ORCID works list and the paper's PDF
(code checks the PDF text, then one agent reads it). The KG is only read, never changed.

**Rules since 2026-11-26** ([decisions.md](decisions.md) D40–D45):
- **The KG is the target (D45).** RIS is just one more source; the KG is only read.
- **Which values count (D44).** If the paper shows a value, the paper is always right. If it doesn't, one source
  is enough, or several sources that agree. A disagreement goes to review. RIS counts as a source.
- **Name matching (D40).** Names that code can't match go to two judge agents; a verdict counts only if both give it.

Many values are ambiguous: a paper can have two correct-looking years, two ISSNs or two names for its publisher.
This document lists each case we met in the test runs on 15 papers, with a real example and how we decided to
handle it. **Please check each decision.** The full list of rules, including those decided earlier, is in
[decisions.md](decisions.md).

## Results of the test run (15 papers, 324 KG values, rules of 2026-11-26)

| | Before | After applying the values found |
|---|---|---|
| KG has a value, or is correctly empty | 274 (85%) | 301 (93%) |
| KG value confirmed correct | 218 (67%) | 278 (86%) |
| KG value wrong | 33 (13% of the KG's 261 values) | 0 (each has a correction) |
| KG value missing | 50 (15%) | 23 (7%, not found in any source) |
| Needs human review | 10 (3%) | 10 |

The 33 wrong KG values:

| What | Count | Example | Source of the correction |
|---|---|---|---|
| Affiliation (the KG stores the person's current institution, or an OpenAlex mix-up) | 21 | 46413: "Kreiskrankenhaus Gummersbach" (a hospital) instead of TU Dortmund | the paper + OpenAlex (19), OpenAlex + Crossref (2) |
| Invalid ISSN, cut out of the ISBN | 5 | 46420: "54087700" → delete | ISSN check digit |
| Initials only | 5 | 46413: "Naujoks, B" → "Naujoks, Boris" | the paper + OpenAlex + Crossref (4), OpenAlex + Crossref (1) |
| Abstract (only the first part) | 1 | 46298 | the paper |
| Venue | 1 | 46300 (N9) | the paper |

The 27 filled values:
- **From the paper alone:** 13 (5 series volumes, 4 keyword lists, 3 ISBNs, 1 abstract).
- **Paper + another source:** 7 (4 publishers with Crossref, 2 affiliations with OpenAlex, 1 ORCID from OpenAlex
  plus the ORCID works list).
- **No paper (Crossref, OpenAlex or RIS):** 7 (3 ISSNs, 2 publishers, 1 ISBN, and 1 venue from RIS: the KG lost
  the venue of 46422).

**Reviewer check.** A separate agent re-checked every correction and fill against the PDF and the live Crossref,
OpenAlex and RIS records ([kg-corrections-v2.xlsx](../reports/kg-corrections-v2.xlsx),
[kg-fills-v2.xlsx](../reports/kg-fills-v2.xlsx), column "Verdict"). Its results:
- **Corrections:** 33 of 33 yes.
- **Fills:** 26 of 27 yes. The exception is the 46423 publisher (M3).

**Still in review (10 values):**
- **No source has the value (6):** the affiliations of 46416, 46419 and 46422, the three papers without a PDF
  (O10). RIS has no affiliations.
- **Sources disagree (4):** all on 46299 (M1).

The 23 values missing everywhere are mostly from 46419 (7) and 46422 (5), which have neither a DOI nor a PDF.

Also found (counted separately, N7): 26 duplicate KG nodes on 11 of the 15 papers, e.g. editors stored twice (the 5
editors of 46420 as 8 nodes), one person node with 2 or 3 ORCIDs (46298, 46414), a journal stored as 2–4 venue nodes
(46299, 46416, 46417, 46423), and a broken name ("Et Al. Tran, T.", 46301).

Values are workflow results and not yet hand checked.

## Table 1: questions from the first runs

| # | Question | Example | Decision | Decided by |
|---|---|---|---|---|
| O2 | Should the paper's abstract replace the one in RIS? | 46298: RIS has only the first part of the printed abstract. 46421: RIS has the typo "XSGA-II" for "NSGA-II". 46420: "Kolmogorow" vs. "Kolmogorov" | Similarity ≥ 0.8: the same abstract, RIS's stays. Below 0.8: the paper's abstract replaces RIS's. The paper alone confirms an abstract (databases often have none) | User (the last point: Claude's reading) |
| O6 | Peer-reviewed flag: no paper states it, and the publisher pages that do need a login | All 15 papers | The flag is optional for every publication type, so it is not looked up | User |
| O7 | Open-access status: only OpenAlex has it (Unpaywall would need a contact email) | All papers | OpenAlex alone is accepted (now part of the general one-source rule, D44) | User |
| O9 | Papers without a DOI | 46419, 46422 (2006/2008 workshop and conference papers) | The DOI stays empty; an empty DOI counts as correct | User |
| O10 | Papers whose PDF can't be downloaded | 46299 (MIT Press) and 46417 (Taylor & Francis) refuse scripted downloads even on the UPB VPN; 46416 has no known PDF link; 46419, 46422 have no DOI | **Open.** Suggested: save these 5 PDFs by hand; they cause most of the values still in review | Open |

## Table 2: questions from this run

| # | Question | Example | Decision | Decided by |
|---|---|---|---|---|
| N1 | "Not found anywhere" or "the paper doesn't have it"? | 11 keyword values: many papers print no author keywords, so an empty KG field is right | If the paper was read and doesn't print the value, an empty KG value counts as correct, not as missing | User accepted Claude's suggestion |
| N2 | How to fix an invalid ISSN | 4 KG ISSNs are cut from the ISBN ("54087700", "03130229"); chapters in a book series get no series ISSN | Delete the invalid ISSN; don't replace it with the series ISSN | User accepted Claude's suggestion |
| N3 | Affiliation: the KG stores one per person, the paper prints one per paper | 21 KG affiliations are the person's current institution, e.g. "Paderborn University; University of Münster" for papers written at TU Dortmund | Store the affiliation per paper: the one printed on that paper (from the paper, OpenAlex and Crossref; the paper decides). Report the KG's per-person design as an issue | User |
| N4 | Is the proceedings ISBN in an IEEE footer the paper's ISBN? | 46413, 46415: "978-1-4244-2959-2/09 $25.00 © 2009 IEEE"; 46421 prints the ISBN-10 "1-4244-1340-0" | Yes: for a conference paper the proceedings ISBN is its ISBN; ISBN-10 counts too | User accepted Claude's suggestion |
| N5 | Names with initials only | The KG has "Weihs, C" (Claus Weihs) | Counts as "KG incomplete"; the correction is the full name printed on the paper | User accepted Claude's suggestion |
| N6 | Author order | The KG stores no order; RIS lists the authors of 46300 in a different order than the paper | The paper's order is right; a different order in RIS is a RIS error | User accepted Claude's suggestion |
| N7 | Duplicate nodes in the KG | The 5 editors of 46420 are stored as 8 person nodes; a venue can exist twice on one paper | Count them as KG errors, separately from wrong values | User accepted Claude's suggestion |
| N8 | Publication type of conference papers | RIS type `conference` becomes "Sonstiger Publikationstyp" ("other") in the KG, for every conference paper, because the KG has no conference-paper type | **Open.** Suggested: not an error in each paper but one rule in how the KG is built from RIS; report it once to the KG maintainers (DICE), with the number of affected papers, and leave it out of the per-paper statistics | Open |
| N9 | Venue when the paper and Crossref disagree | 46300: RIS "Hate Speech — Definitionen, Ausprägungen, Lösungen", the paper prints "Hate Speech, Aktivismus- und Propagandaforschung" | The venue is the title of the book the chapter is in; a human checks this case | User accepted Claude's suggestion |

## Table 3: questions from the run of 2026-11-26

| # | Question | Example | Decision | Decided by |
|---|---|---|---|---|
| M1 | Two records merged into one KG node | 46299: the KG has two years (2023; 2024), two first pages (1; 211) and two ISSNs (print and electronic), apparently from the journal article and a second record | **Open.** The 4 values stay in review; no PDF (O10) | Open |
| M2 | Is a different spelling of the same publisher a wrong KG value? | 46301, 46414, 46420: the KG has "Springer Berlin Heidelberg", the paper prints "Springer-Verlag Berlin Heidelberg" | Not wrong. The judges now also compare the KG's value with the workflow's (D40), and both said "same" for both Springer pairs, so the 3 KG values count as correct (D22) | Two judge agents, 2026-11-27 |
| M3 | The paper and Crossref name the publisher differently, with no KG value | 46423: the paper prints "Springer-Verlag", Crossref has "Springer Science and Business Media LLC" | The paper decides (D44), so the fill is "Springer-Verlag". The workflow listed Crossref as agreeing, because both names share the word "Springer". The reviewer said "no" because Crossref's name is different. The value stands; only the source list is too generous | User rule D44; the case still needs a human look |
| M4 | RIS alone confirms a value, but the KG is built from RIS | When no other source has a value, RIS agreeing with the KG is not an independent check | The user chose "RIS counts like any source" (D44) | User |
| M5 | Venue names the judges couldn't settle | 2 CEC (IEEE Congress on Evolutionary Computation) venue pairs: both judges said "unsure" | They stay unsettled; a human compares them | Two judge agents (D40) |

## Questions for the supervisor

1. Are the decisions in the tables acceptable, especially N1 (an empty value can be correct), N3 (affiliation per
   paper), O2 (when the paper's abstract replaces RIS's) and D44 (the paper always wins; otherwise one source is
   enough)?
2. N8: should the conference-paper type be reported to DICE as a mapping issue?
3. O10: is it acceptable to download the 5 blocked PDFs by hand?
4. M1: should the merged 46299 record be reported as a KG error?
