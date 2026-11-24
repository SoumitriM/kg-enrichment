// Builds docs/presentation/UPB-KG-and-source-checks.pptx: a short brief on how the UPB knowledge graph
// gets its data, the current plan and the source rule, with examples from heike-tested-papers.xlsx.
//   cd scripts/deck && node build_brief.js
//   then PDF:  soffice --headless --convert-to pdf --outdir ../../docs/presentation ../../docs/presentation/UPB-KG-and-source-checks.pptx
// Numbers are from the runs up to 2026-10-29 (final_metadata.json, audit_report.json), written in here.
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require("./apply_theme.js");

const OUT = path.resolve(__dirname, "../../docs/presentation/UPB-KG-and-source-checks.pptx");
const SHOTS = path.join(__dirname, "shots");

const THEME = {
  name: "UPB Metadata",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1E293B", lt1: "FFFFFF", dk2: "0F3B4C", lt2: "EEF4F6",
    accent1: "0E7C86", accent2: "D97706", accent3: "B91C1C", accent4: "15803D",
    accent5: "64748B", accent6: "1D4ED8", hlink: "0E7C86", folHlink: "64748B",
  },
};
const T = THEME.colors;
const BORDER = "CBD5DD";

async function icon(Comp, color = "#FFFFFF") {
  const svg = renderToStaticMarkup(React.createElement(Comp, { size: 256, color }));
  const buf = await sharp(Buffer.from(svg)).resize(256, 256).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  pres.title = "How the UPB knowledge graph gets its data, and how we check it";
  pres.author = "Soumitri";
  const C = pres.SchemeColor;
  const S = pres.ShapeType;

  // ------------------------------------------------------------ layouts
  pres.defineSlideMaster({
    title: "TITLE",
    background: { color: C.text2 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", align: "left", x: 0.8, y: 1.7, w: 11.7, h: 1.9, fontSize: 44, bold: true, color: C.background1, valign: "bottom", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.8, w: 11.0, h: 1.2, fontSize: 20, color: C.background2, valign: "top", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "SECTION",
    background: { color: C.text2 },
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.8, y: 2.3, w: 11.7, h: 0.5, fontSize: 18, bold: true, color: C.accent2, margin: 0 }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", align: "left", x: 0.8, y: 2.85, w: 11.7, h: 1.3, fontSize: 40, bold: true, color: C.background1, valign: "top", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "desc", type: "body", x: 0.8, y: 4.25, w: 11.0, h: 1.0, fontSize: 20, color: C.background2, valign: "top", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: C.background1 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", align: "left", x: 0.6, y: 0.35, w: 12.1, h: 0.85, fontSize: 32, bold: true, color: C.text2, valign: "middle", margin: 0 }, text: "" } },
      { text: { text: "UPB publication metadata · October 2026", options: { x: 0.6, y: 7.02, w: 6, h: 0.3, fontSize: 10, color: C.accent5, margin: 0 } } },
    ],
    slideNumber: { x: 12.2, y: 7.02, w: 0.5, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
  });
  pres.defineSlideMaster({
    title: "CLOSING",
    background: { color: C.text2 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", align: "left", x: 0.6, y: 0.45, w: 12.1, h: 0.9, fontSize: 36, bold: true, color: C.background1, valign: "middle", margin: 0 }, text: "" } },
    ],
    slideNumber: { x: 12.2, y: 7.02, w: 0.5, h: 0.3, fontSize: 10, color: C.background2, align: "right" },
  });

  // ------------------------------------------------------------ helpers
  const shadow = () => ({ type: "outer", color: "000000", blur: 8, offset: 2, angle: 90, opacity: 0.12 });
  let n = 0;
  const id = (p) => `${p}-${++n}`;

  async function iconCircle(slide, Comp, x, y, d, fill) {
    slide.addShape(S.ellipse, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: id("icon-circle") });
    const inset = d * 0.24;
    slide.addImage({ data: await icon(Comp), x: x + inset, y: y + inset, w: d - 2 * inset, h: d - 2 * inset, altText: "icon", objectName: id("icon") });
  }
  function card(slide, x, y, w, h, fill = C.background2) {
    slide.addShape(S.roundRect, { x, y, w, h, rectRadius: 0.12, fill: { color: fill }, line: { color: fill }, objectName: id("card") });
  }
  function text(slide, t, opts) {
    slide.addText(t, { isTextBox: true, margin: 0, valign: "top", fontSize: 14, color: C.text1, objectName: id("text"), ...opts });
  }
  function box(slide, t, x, y, w, h, fill, color = C.background1, size = 14) {
    slide.addText(t, { shape: S.roundRect, rectRadius: 0.1, x, y, w, h, fill: { color: fill }, line: { color: fill }, color, fontSize: size,
      align: "center", valign: "middle", margin: 6, isTextBox: true, shadow: shadow(), objectName: id("box") });
  }
  function arrow(slide, x1, y1, x2, y2, color = C.accent5) {
    const opts = { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1),
      line: { color, width: 2.25, endArrowType: "triangle" }, objectName: id("arrow") };
    if (x2 < x1) opts.flipH = true;
    if (y2 < y1) opts.flipV = true;
    slide.addShape(S.line, opts);
  }
  function chip(slide, t, x, y, w, fill) {
    slide.addText(t, { shape: S.roundRect, rectRadius: 0.15, x, y, w, h: 0.36, fill: { color: fill }, line: { color: fill }, color: C.background1,
      fontSize: 12, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: id("chip") });
  }
  const content = (title, section) => {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
    s.addText(title, { placeholder: "title" });
    return s;
  };
  const section = (kicker, title, desc, sectionTitle) => {
    const s = pres.addSlide({ masterName: "SECTION", sectionTitle });
    s.addText(kicker, { placeholder: "kicker" });
    s.addText(title, { placeholder: "title" });
    s.addText(desc, { placeholder: "desc" });
    return s;
  };
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
  const ok = (t) => ({ text: t, options: { bold: true, color: C.accent4 } });
  const bad = (t) => ({ text: t, options: { bold: true, color: C.accent3 } });
  const warn = (t) => ({ text: t, options: { bold: true, color: C.accent2 } });
  const table = (s, rows, opts) => s.addTable(rows, { fontSize: 12, color: C.text1, valign: "middle",
    border: { type: "solid", pt: 0.5, color: BORDER }, margin: [0.03, 0.07, 0.03, 0.07], objectName: id("table"), ...opts });

  // ============================================================ 1 · Title
  pres.addSection({ title: "Brief" });
  let s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Brief" });
  s.addText("How the UPB knowledge graph gets its data, and how we check it", { placeholder: "title" });
  s.addText("RIS, OpenAlex and the knowledge graph · the plan · the source rule, with examples from the Trautmann test papers", { placeholder: "body" });
  text(s, "Soumitri · 29 October 2026", { x: 0.8, y: 6.65, w: 6, h: 0.35, fontSize: 12, color: C.background2 });

  // ============================================================ 2 · How the KG is built
  s = content("The UPB knowledge graph = RIS + OpenAlex enrichment", "Brief");
  {
    box(s, "RIS UPB\nthe university's publication database", 0.6, 1.5, 3.2, 1.3, C.accent1, C.background1, 15);
    box(s, "OpenAlex\nopen scholarly database", 0.6, 4.1, 3.2, 1.3, C.accent5, C.background1, 15);
    box(s, "UPB knowledge graph\n(DICE group, SPARQL)", 6.0, 2.75, 3.0, 1.5, C.text2, C.background1, 16);
    arrow(s, 3.8, 2.15, 6.0, 3.25, C.accent1);
    arrow(s, 3.8, 4.75, 6.0, 3.85, C.accent5);
    text(s, "all paper fields: title, year, authors, DOI, venue, pages, ISBN, publisher …", { x: 0.6, y: 2.9, w: 3.6, h: 0.65, fontSize: 12, color: C.accent1, bold: true });
    text(s, "topics · author IDs · affiliations (latest, not per paper)", { x: 0.6, y: 5.5, w: 3.6, h: 0.65, fontSize: 12, color: C.accent5, bold: true });
    card(s, 9.4, 1.4, 3.3, 4.0);
    text(s, [
      { text: "What this means", options: { bold: true, breakLine: true, color: C.text2 } },
      { text: "Missing in RIS = missing in the KG. OpenAlex does not fill RIS gaps.", options: { bullet: true, breakLine: true } },
      { text: "Affiliations come from OpenAlex: a person's recent institutions, stored on the person, not per paper.", options: { bullet: true, breakLine: true } },
      { text: "The conversion adds errors: ISSNs cut from ISBNs, conference papers typed as \"other\", editors stored twice, no author order.", options: { bullet: true } },
    ], { x: 9.6, y: 1.55, w: 2.95, h: 3.7, fontSize: 13, paraSpaceAfter: 8 });
  }
  s.addNotes("The knowledge graph copies the paper data from RIS. OpenAlex is used only to enrich people and topics; it is not used to fill missing RIS fields. That is why gaps in RIS stay gaps in the KG, and why affiliations in the KG reflect where people are now, not where they were.");

  // ============================================================ 3 · Example 46420
  s = content("Example: RIS 46420 (PPSN 2008) in the knowledge graph", "Brief");
  {
    const rows = [
      [hdr("Property"), hdr("Value in the KG"), hdr("Comes from"), hdr("Correct?")],
      ["Title, year, pages 825–836, DOI", "as in RIS", "RIS", ok("yes")],
      ["Volume", "missing", "RIS (missing there too)", bad("missing: LNCS 5199")],
      ["ISSN", "\"54087700\"", "KG conversion", bad("no: cut from the ISBN (real 0302-9743)")],
      ["Publication type", "\"Sonstiger Publikationstyp\" (other)", "KG mapping", bad("no: conference paper")],
      ["Editors", "5 people stored as 8 nodes", "KG conversion", bad("no: duplicates")],
      ["Trautmann's affiliation", "Paderborn University; University of Münster", "OpenAlex", bad("no: paper says TU Dortmund")],
      ["Preuss's affiliation", "Leiden University", "OpenAlex", bad("no: paper says TU Dortmund")],
      ["Mehnen's affiliation", "University of Strathclyde", "OpenAlex", bad("no: paper says Cranfield University")],
      ["Topics", "AI · Computer Science · Computational Theory", "OpenAlex", "n/a (not the authors' keywords)"],
    ];
    table(s, rows, { x: 0.6, y: 1.4, w: 12.1, colW: [2.7, 3.9, 2.3, 3.2], rowH: 0.46, fontSize: 13 });
  }
  s.addNotes("One paper shows all three origins: the paper fields are copied from RIS, including what RIS misses; the KG conversion breaks the ISSN, the type and the editors; and OpenAlex supplies affiliations that are correct today but wrong for 2008.");

  // ============================================================ 4 · Where KG errors come from
  s = content("KG audit: 26 confirmed errors in 10 papers", "Brief");
  {
    const stats = [
      ["17", "wrong affiliations", "OpenAlex enrichment: today's institution instead of the one printed on the paper", C.accent3],
      ["7", "wrong publication types", "KG mapping: RIS \"conference\" becomes \"Sonstiger Publikationstyp\"", C.accent2],
      ["2", "invalid ISSNs", "KG conversion: digits cut out of the ISBN", C.accent2],
    ];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.1;
      card(s, x, 1.5, 3.9, 3.0);
      text(s, stats[i][0], { x: x + 0.3, y: 1.7, w: 3.3, h: 0.9, fontSize: 48, bold: true, fontFace: THEME.headFontFace, color: stats[i][3] });
      text(s, stats[i][1], { x: x + 0.3, y: 2.65, w: 3.3, h: 0.45, fontSize: 18, bold: true, color: C.text2 });
      text(s, stats[i][2], { x: x + 0.3, y: 3.15, w: 3.3, h: 1.2, fontSize: 13 });
    }
    card(s, 0.6, 4.8, 12.1, 1.5);
    await iconCircle(s, fa.FaSearch, 0.85, 5.15, 0.75, C.accent1);
    text(s, [
      { text: "How we checked: ", options: { bold: true } },
      { text: "for Heike Trautmann's 10 oldest papers, every KG value was compared with the published paper (publisher page or PDF), then Crossref. A second agent re-checked each claimed error; 1 claim was rejected. 133 values matched." },
    ], { x: 1.85, y: 4.95, w: 10.65, h: 1.2, fontSize: 14, valign: "middle" });
  }
  s.addNotes("The core bibliographic data is mostly right. The errors are in what the KG adds: OpenAlex affiliations and its own type and ISSN mapping.");

  // ============================================================ 5 · The plan
  s = content("What we are doing: two pipelines", "Brief");
  {
    const rows = [
      ["1 · Fill RIS gaps", C.accent1, ["RIS record\n(what is missing)", "Free APIs\nCrossref · OpenAlex\nUnpaywall · ORCID", "Agents\nweb research +\nindependent verifier", "Publisher page /\nPDF over the VPN", "Excel: value +\n[source] or review"]],
      ["2 · Audit the KG", C.accent2, ["KG values\n(SPARQL)", "Free APIs\nCrossref · OpenAlex", "Agent reads the\npublished paper", "Second agent\nchecks each error", "Excel: KG value +\ncorrection [source]"]],
    ];
    for (let r = 0; r < 2; r++) {
      const y = 1.55 + r * 2.35;
      text(s, rows[r][0], { x: 0.6, y, w: 6, h: 0.45, fontSize: 18, bold: true, color: rows[r][1] });
      for (let i = 0; i < 5; i++) {
        const x = 0.6 + i * 2.48;
        box(s, rows[r][2][i], x, y + 0.55, 2.15, 1.3, i === 4 ? C.text2 : rows[r][1], C.background1, 12);
        if (i < 4) arrow(s, x + 2.15, y + 1.2, x + 2.48, y + 1.2);
      }
    }
    text(s, "Both feed one Excel (heike-tested-papers.xlsx). Nothing is written back to RIS: a person reviews and enters the values.",
      { x: 0.6, y: 6.35, w: 12.1, h: 0.4, fontSize: 13, italic: true, color: C.accent5 });
  }
  s.addNotes("Pipeline 1 fills what RIS is missing, databases first, agents only for what the databases lack. Pipeline 2 checks what the knowledge graph shows against the published paper. Both write into the same Excel, with the source of every value.");

  // ============================================================ 6 · The rule
  s = content("The source rule (since 29 October)", "Brief");
  {
    const rules = [
      [fa.FaDatabase, "Each source counts once", "Crossref, OpenAlex, Unpaywall, ORCID, publisher page / PDF, dblp. (doi.org returns Crossref's record, so it counts as Crossref.)"],
      [fa.FaCheckDouble, "RIS value: confirm with 2 others", "RIS is the original. Title, year, authors and the other fields are compared with Crossref and OpenAlex."],
      [fa.FaPlusCircle, "Missing value: 2 must agree", "A new value is accepted when at least 2 sources give the same value."],
      [fa.FaUserCheck, "Otherwise: human review", "Sources disagree, or only 1 source could be checked. Same rule for authors and for the KG audit."],
    ];
    for (let i = 0; i < 4; i++) {
      const x = 0.6 + (i % 2) * 6.15, y = 1.45 + Math.floor(i / 2) * 1.75;
      card(s, x, y, 5.95, 1.55);
      await iconCircle(s, rules[i][0], x + 0.25, y + 0.42, 0.7, C.accent1);
      text(s, [{ text: rules[i][1], options: { bold: true, breakLine: true, color: C.text2, fontSize: 16 } }, { text: rules[i][2] }],
        { x: x + 1.2, y: y + 0.15, w: 4.6, h: 1.3, fontSize: 13, valign: "middle" });
    }
    card(s, 0.6, 5.1, 12.1, 1.3, C.background2);
    text(s, [
      { text: "Tie-break: ", options: { bold: true } },
      { text: "without 2 agreeing sources, an agent may read only the publisher's page (from the DOI) or the paper's PDF. Code checks it: right host, PDF contains the title, quoted text contains the value. " },
      { text: "Trade-off: ", options: { bold: true, color: C.accent3 } },
      { text: "OpenAlex copies many fields from Crossref, so a wrong publisher deposit can still pass with 2 agreeing sources.", options: { color: C.accent3 } },
    ], { x: 0.85, y: 5.2, w: 11.6, h: 1.1, fontSize: 13, valign: "middle" });
  }
  s.addNotes("The rule is simple: every source counts once, two must agree, and everything else goes to a person. It applies equally to values already in RIS, values we add, and corrections to the knowledge graph.");

  // ============================================================ 7 · How to read the Excel
  s = content("How to read the Excel", "Brief");
  {
    const rows = [
      [hdr("What the cell says (real examples)"), hdr("Meaning"), hdr("Colour")],
      ["✓ RIS value confirmed  [source: Crossref + OpenAlex]", "RIS value checked by 2 sources", "none"],
      ["0026-1335; 1435-926X  [source: Crossref + OpenAlex]", "missing in RIS, filled: 2 sources agree", "original cell red (missing)"],
      ["Cranfield University, UK  [source: OpenAlex + paper PDF (ieeexplore.ieee.org)]", "filled: confirmed by the paper itself", "original cell red"],
      ["? RIS value confirmed  [source: Crossref]  (one source only – review)", "only 1 source could check it", { text: "corrected cell yellow", options: { color: C.accent2, bold: true } }],
      ["? RIS confirmed by OpenAlex; differs: 2024  [source: Crossref]  (sources disagree – review)", "sources disagree", { text: "orange + yellow", options: { color: C.accent3, bold: true } }],
      ["? … [source: OpenAlex + index (pub.orcid.org) – name search, not counted]", "an ORCID found by name only never counts", { text: "yellow", options: { color: C.accent2, bold: true } }],
      ["not found – review", "no source has the value", { text: "yellow", options: { color: C.accent2, bold: true } }],
    ];
    table(s, rows, { x: 0.6, y: 1.4, w: 12.1, colW: [6.9, 3.2, 2.0], rowH: 0.56, fontSize: 12 });
    text(s, "Each row links to the paper's PDF (paper-pdfs/ folder next to the Excel) or the publisher page. Hover a cell for the source URL.",
      { x: 0.6, y: 6.15, w: 12.1, h: 0.4, fontSize: 12, italic: true, color: C.accent5 });
  }
  s.addNotes("Every value says where it came from. A question mark means a person has to look at it, and the cell says why: one source only, sources disagree, or nothing found.");

  // ============================================================ 8 · Differs examples
  s = content("Examples: values that differ → review", "Brief");
  {
    const rows = [
      [hdr("Paper"), hdr("Field"), hdr("In RIS"), hdr("Other sources say"), hdr("Likely reason")],
      ["46300", "Authors", "… Riehle, Becker, Trautmann …", "… Riehle, Trautmann, Becker …  [Crossref + OpenAlex]", "author order wrong in RIS"],
      ["46423", "Year", "2006", "2005  [Crossref + OpenAlex]", "online 2005, print issue 2006"],
      ["46299", "Year", "2023", "2024 [Crossref] · 2023 [OpenAlex]", "online 2023, issue 2024"],
      ["46299", "Pages", "1–25", "211–216  [Crossref + OpenAlex]", "RIS has the preprint pages?"],
      ["46299", "ISSN", "1063-6560 (print)", "1530-9304 (online)  [Crossref]", "both valid: Crossref lists only one"],
      ["46300", "Publisher", "VS Verlag für Sozialwissenschaften", "Springer Fachmedien Wiesbaden  [Crossref]", "imprint vs company"],
    ];
    table(s, rows, { x: 0.6, y: 1.4, w: 12.1, colW: [0.9, 1.2, 3.0, 4.0, 3.0], rowH: 0.6, fontSize: 12 });
    card(s, 0.6, 5.85, 12.1, 0.75);
    text(s, "Not every difference is an error (print vs online year, two ISSNs). That is why they go to a person, not straight into RIS.",
      { x: 0.85, y: 5.9, w: 11.6, h: 0.65, fontSize: 14, valign: "middle" });
  }
  s.addNotes("These came out of checking values RIS already has. Some are real errors, like the author order; others are two valid values, like print and online years. A person decides.");

  // ============================================================ 9 · One source examples
  s = content("Examples: only one source → review", "Brief");
  {
    const rows = [
      [hdr("Case"), hdr("Example"), hdr("Why only one"), hdr("What would settle it")],
      ["LNCS venue", "46297 venue  [Crossref]", "OpenAlex names the book series (\"Lecture notes in computer science\")", "publisher page"],
      ["Paper without DOI", "46419 title, year, authors  [OpenAlex]", "not in Crossref at all (2008 conference)", "the paper / a person"],
      ["Keywords", "every paper", "no API has authors' keywords; RIS had none for 15 of 15", "publisher page / PDF"],
      ["Editors", "every paper", "Crossref had editors for 0 of 15", "publisher page / PDF"],
      ["Affiliation", "46421 Tiwari (KG)  [OpenAlex only]", "Crossref rarely has affiliations (4 of 41 authors)", "PDF over the VPN"],
      ["ORCID", "46300 co-authors  [OpenAlex + name search]", "a name search does not tie the person to the paper", "ORCID works list / paper"],
      ["KG correction", "46423 ISSN  [Crossref]", "the audit took one source per value", "re-check with 2 sources"],
    ];
    table(s, rows, { x: 0.6, y: 1.4, w: 12.1, colW: [1.9, 3.4, 4.3, 2.5], rowH: 0.6, fontSize: 12 });
  }
  s.addNotes("Single-source values are mostly fields no free database has: keywords, editors, affiliations. The publisher page or the PDF over the UPB VPN is what settles them.");

  // ============================================================ 10 · Which fields reach 2 sources
  s = content("Which fields can reach 2 sources from the free APIs?", "Brief");
  {
    const cols = [
      ["Usually yes", C.accent4, "Title · Year · Authors · DOI · ISSN · Volume · Issue · Pages · Abstract · Publisher · Publication type · Landing URL · Open-access status · ORCID (Crossref, OpenAlex, ORCID works list)"],
      ["Sometimes", C.accent2, "Venue (not for LNCS) · Language · Affiliation (OpenAlex; Crossref for 4 of 41 authors) · papers without a DOI (often only OpenAlex)"],
      ["Need the page or PDF", C.accent3, "Keywords · Editors · ISBN (Crossref only) · Publisher place · Edition · Peer-reviewed flag"],
    ];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.1;
      card(s, x, 1.45, 3.9, 3.0);
      chip(s, cols[i][0], x + 0.25, 1.65, 2.6, cols[i][1]);
      text(s, cols[i][2], { x: x + 0.25, y: 2.2, w: 3.4, h: 2.1, fontSize: 15 });
    }
    text(s, "The publisher page is read directly from the DOI (no web search). Web search is only needed for papers without a DOI.",
      { x: 0.6, y: 4.7, w: 12.1, h: 0.4, fontSize: 13, italic: true, color: C.accent5 });
  }
  s.addNotes("For most bibliographic fields Crossref and OpenAlex together are enough. Keywords, editors and similar fields only exist on the publisher page or in the PDF, so those always need that step.");

  // ============================================================ 11 · Results so far
  s = content("Results so far (10 + 10 papers)", "Brief");
  {
    const stats = [
      ["72 of 109", "missing RIS values filled and accepted", "37 go to review", C.accent4],
      ["39 of 74", "RIS paper values confirmed by 2 sources", "6 differ · 29 have 1 or no source", C.accent1],
      ["39 of 49", "RIS author names / ORCIDs confirmed", "10 go to review", C.accent1],
      ["26", "confirmed errors in the KG", "17 affiliations · 7 types · 2 ISSNs", C.accent3],
    ];
    for (let i = 0; i < 4; i++) {
      const x = 0.6 + (i % 2) * 6.15, y = 1.45 + Math.floor(i / 2) * 2.45;
      card(s, x, y, 5.95, 2.2);
      text(s, stats[i][0], { x: x + 0.35, y: y + 0.2, w: 5.3, h: 0.8, fontSize: 40, bold: true, fontFace: THEME.headFontFace, color: stats[i][3] });
      text(s, stats[i][1], { x: x + 0.35, y: y + 1.05, w: 5.3, h: 0.45, fontSize: 16, bold: true, color: C.text2 });
      text(s, stats[i][2], { x: x + 0.35, y: y + 1.5, w: 5.3, h: 0.45, fontSize: 14 });
    }
  }
  s.addNotes("Gap filling: two thirds of the missing values are filled with two sources. Checking what RIS already has finds real differences. The KG audit found 26 errors, mostly affiliations from OpenAlex.");

  // ============================================================ 12 · Next steps
  s = pres.addSlide({ masterName: "CLOSING", sectionTitle: "Brief" });
  s.addText("Next steps", { placeholder: "title" });
  {
    const steps = [
      ["Human review", "of the open values in the Excel, with the PDFs in paper-pdfs/"],
      ["Run the rest", "of Heike Trautmann's papers, on the UPB VPN so the PDFs download"],
      ["Check RIS differences", "on the publisher page too, not only in the Excel"],
      ["Re-check KG corrections", "with 2 sources, like gap filling"],
      ["Report to the DICE group", "affiliations should come from the paper, not from OpenAlex's current data"],
    ];
    for (let i = 0; i < steps.length; i++) {
      const y = 1.7 + i * 1.0;
      s.addText(String(i + 1), { shape: S.ellipse, x: 0.6, y, w: 0.65, h: 0.65, fill: { color: C.accent2 }, line: { color: C.accent2 }, color: C.background1,
        fontSize: 20, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: id("num") });
      text(s, [{ text: steps[i][0] + "  ", options: { bold: true, color: C.background1 } }, { text: steps[i][1], options: { color: C.background2 } }],
        { x: 1.5, y: y - 0.02, w: 11.2, h: 0.7, fontSize: 18, valign: "middle" });
    }
  }

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch((e) => { console.error(e); process.exit(1); });
