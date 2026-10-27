# Venue, publisher, organisation and topic nodes

Counts and coverage measured 2026-10-27. `…` = `http://upbkg.data.dice-research.org`

## Venue (`schema:isPartOf` target)

- **IRI:** `…/id/venue/<hash>` · **Type:** `schema:CreativeWork` · **Count:** 27,272
- What it is: the journal, proceedings volume or book a paper appeared in.

| Property | Venues with it | Notes |
|---|---|---|
| `schema:name` | 27,272 (100%) | e.g. "Parallel Problem Solving from Nature – PPSN X", "Metrika" |
| `schema:issn` | 2,425 | The only place ISSN is a property of its own (on papers it is `"ISSN:…"` text). |
| Paper-like properties (`upbv:publicationType`, `schema:editor`, `schema:isbn`, `schema:volumeNumber`, …) | ~236 | Some venues are themselves RIS records, e.g. an edited proceedings volume (`Konferenzband`). |

Problem seen: the same venue can exist as two nodes on one paper (e.g. "Metrika" ×2 on
46423, "Engineering Optimization" ×2 on 46417).

## Publisher (`schema:publisher` target)

- **IRI:** `…/id/org/<hash>` · **Type:** `schema:Organization` · **Count:** 3,342

| Property | Publishers with it | Notes |
|---|---|---|
| `schema:name` | 3,342 (100%) | Free text from RIS, e.g. "Springer Berlin Heidelberg", "Taylor Francis". Garbled values exist ("Copyright C.O.C. Com. org. Conv."). |
| `schema:location` | 841 (25%) | Publisher place, e.g. "Berlin, Heidelberg" |

## Organisation (`schema:affiliation` target)

- **IRI:** `…/ror/<ROR id>` · **Type:** `schema:Organization` · **Count:** 4,047
- Linked from **person** nodes, not from papers. Data comes from ROR / OpenAlex.

| Property | Orgs with it | Example (`…/ror/01k97gp34`) |
|---|---|---|
| `schema:name` | 4,047 (100%) | TU Dortmund University |
| `schema:sameAs` | 4,047 (100%) | `https://ror.org/01k97gp34`, `https://openalex.org/I200332995` |
| `schema:addressCountry` | 4,047 | Germany, DE |
| `schema:addressLocality` | 4,040 | Dortmund |
| `schema:latitude` / `schema:longitude` | 4,040 | 51.51 / 7.47 |
| `schema:continent` | 4,025 | Europe |
| `schema:department` | 1 | |

## Topic (`schema:about` target)

- **IRI:** OpenAlex concept IRIs, e.g. `https://openalex.org/fields/17`, `https://openalex.org/subfields/1702` · **Count:** 261
- Added from OpenAlex, not from RIS. Machine-assigned research areas, not author keywords.

| Property | Example |
|---|---|
| `schema:name` | `openalex.org/subfields/1702` → "Artificial Intelligence" |
