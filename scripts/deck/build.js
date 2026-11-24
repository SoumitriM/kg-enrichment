// Builds docs/presentation/UPB-metadata-overview.pptx
//
//   cd scripts/deck && npm install && ./screenshots.sh && node build.js
//   then PDF:  soffice --headless --convert-to pdf --outdir ../../docs/presentation ../../docs/presentation/UPB-metadata-overview.pptx
//
// The numbers on the slides are the results of the runs on 2026-10-12 (pilot) and 2026-10-19 (KG audit);
// they are written into this file, not read from output/. Update them here if the runs change.
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require("./apply_theme.js");

const OUT = path.resolve(__dirname, "../../docs/presentation/UPB-metadata-overview.pptx");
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
  pres.title = "UPB publication metadata: sources, gaps and checks";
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

  // ============================================================ 1 · Title
  pres.addSection({ title: "Overview" });
  let s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Overview" });
  s.addText("Complete and correct metadata for UPB publications", { placeholder: "title" });
  s.addText("What RIS, the UPB knowledge graph and the scholarly databases hold, what is missing, and how we fill and check it", { placeholder: "body" });
  {
    const items = [[fa.FaUniversity, "RIS UPB"], [fa.FaProjectDiagram, "UPB knowledge graph"], [fa.FaGlobeEurope, "OpenAlex · Crossref"], [fa.FaRobot, "Claude agents"]];
    for (let i = 0; i < items.length; i++) {
      const x = 0.8 + i * 2.9;
      await iconCircle(s, items[i][0], x, 5.55, 0.6, i === 3 ? C.accent2 : C.accent1);
      text(s, items[i][1], { x: x + 0.75, y: 5.55, w: 2.0, h: 0.6, valign: "middle", fontSize: 14, color: C.background1 });
    }
    text(s, "Soumitri · October 2026", { x: 0.8, y: 6.65, w: 6, h: 0.35, fontSize: 12, color: C.background2 });
  }
  s.addNotes("This deck explains the project: which websites hold publication metadata, how they connect, what is missing or wrong, and the two tools we built to fill gaps and to check the knowledge graph against the published papers.");

  // ============================================================ 2 · One slide summary
  s = content("The project in one slide", "Overview");
  {
    const cards = [
      [fa.FaExclamationTriangle, C.accent3, "The problem",
        "RIS records are incomplete: only 3 of Heike Trautmann's first 100 records have every required field.\n\nThe UPB knowledge graph is built from RIS and adds errors of its own."],
      [fa.FaTools, C.accent1, "What we built",
        "ris-fill: fills gaps from free databases first, then web search. A value counts only when two independent sources agree; otherwise the publisher's PDF (downloaded over the UPB VPN) decides.\n\nris-kg-audit: checks the knowledge graph against the published paper."],
      [fa.FaSearch, C.accent2, "What we found",
        "Every value carries its source; what no source settles goes to a human with the PDF.\n\nKG audit: 26 confirmed errors in 10 papers: 17 wrong affiliations, 7 wrong publication types, 2 invalid ISSNs."],
    ];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.13;
      card(s, x, 1.5, 3.83, 5.2);
      await iconCircle(s, cards[i][0], x + 0.35, 1.85, 0.7, cards[i][1]);
      text(s, cards[i][2], { x: x + 0.35, y: 2.75, w: 3.2, h: 0.5, fontSize: 20, bold: true, fontFace: THEME.headFontFace, color: C.text2 });
      text(s, cards[i][3], { x: x + 0.35, y: 3.35, w: 3.15, h: 3.2, fontSize: 15 });
    }
  }
  s.addNotes("Three points: RIS is incomplete; we fill gaps from citable sources and verify every value; and the knowledge graph has its own errors, mostly from how it is built, not from RIS.");

  // ============================================================ 3 · Section: sources
  pres.addSection({ title: "Part 1 · The sources" });
  section("Part 1", "The websites and what they hold", "Six sources, and one paper seen through four of them", "Part 1 · The sources");

  // ============================================================ 4 · Six sources
  s = content("Six sources, each with a different job", "Part 1 · The sources");
  {
    const src = [
      [fa.FaUniversity, C.accent1, "RIS UPB", "ris.uni-paderborn.de", "Paderborn's research information system. Researchers enter their own publications. Has title, authors, venue, DOI, pages; no author affiliations."],
      [fa.FaProjectDiagram, C.accent1, "UPB knowledge graph", "upbkg.data.dice-research.org", "Built by the DICE group from RIS plus OpenAlex. Queried with SPARQL. Only reachable from the UPB network or VPN."],
      [fa.FaGlobeEurope, C.accent5, "OpenAlex", "openalex.org", "Free catalogue of almost all scholarly works, authors and institutions. Broad, but assembled automatically, so it can mix people up."],
      [fa.FaBarcode, C.accent5, "Crossref", "api.crossref.org", "The DOI registry. Publishers deposit their own metadata: volume, issue, pages, ISSN, ISBN, publisher."],
      [fa.FaIdBadge, C.accent5, "ORCID · Unpaywall", "orcid.org · unpaywall.org", "ORCID: a researcher's ID, employment history and works list. Unpaywall: whether a paper is open access."],
      [fa.FaFileAlt, C.accent2, "Publisher page · paper", "e.g. link.springer.com", "The version of record. Best evidence for authors and affiliations as printed, abstract and keywords."],
    ];
    for (let i = 0; i < 6; i++) {
      const col = i % 3, row = Math.floor(i / 3);
      const x = 0.6 + col * 4.13, y = 1.45 + row * 2.8;
      card(s, x, y, 3.83, 2.55);
      await iconCircle(s, src[i][0], x + 0.3, y + 0.3, 0.6, src[i][1]);
      text(s, src[i][2], { x: x + 1.05, y: y + 0.28, w: 2.6, h: 0.38, fontSize: 17, bold: true, color: C.text2 });
      text(s, src[i][3], { x: x + 1.05, y: y + 0.66, w: 2.7, h: 0.3, fontSize: 12, color: C.accent5 });
      text(s, src[i][4], { x: x + 0.3, y: y + 1.1, w: 3.3, h: 1.35, fontSize: 14 });
    }
  }
  s.addNotes("RIS is what UPB maintains. The knowledge graph is derived from RIS. OpenAlex, Crossref, ORCID and Unpaywall are free external databases. The publisher page or the paper itself is the version of record and the strongest evidence.");

  // ============================================================ 5 · One paper, four sources
  s = content("One paper, four sources", "Part 1 · The sources");
  {
    text(s, "RIS 46420 · “A Convergence Criterion for Multiobjective Evolutionary Algorithms…”, PPSN X, 2008", { x: 0.6, y: 1.18, w: 12.1, h: 0.32, fontSize: 14, italic: true, color: C.accent5 });
    text(s, "RIS record: what UPB has", { x: 0.6, y: 1.6, w: 6.0, h: 0.3, fontSize: 13, bold: true, color: C.accent1 });
    s.addImage({ path: path.join(SHOTS, "ris_crop.png"), x: 0.6, y: 1.92, w: 5.95, h: 3.42, altText: "RIS record page for publication 46420", objectName: id("shot-ris") });
    s.addShape(S.rect, { x: 0.6, y: 1.92, w: 5.95, h: 3.42, fill: { type: "none" }, line: { color: BORDER, width: 0.75 }, objectName: id("frame") });
    card(s, 0.6, 5.5, 5.95, 1.3);
    text(s, "UPB knowledge graph, same paper (SPARQL, VPN only)", { x: 0.8, y: 5.6, w: 5.6, h: 0.3, fontSize: 13, bold: true, color: C.accent1 });
    text(s, "publicationType  \"Sonstiger Publikationstyp\"\nidentifier       \"ISSN:54087700\"\nauthor Trautmann → Paderborn University", { x: 0.8, y: 5.92, w: 5.6, h: 0.85, fontSize: 13, fontFace: "Courier New" });
    const rx = 6.95, rw = 5.75;
    text(s, "Publisher page (Springer): the version of record", { x: rx, y: 1.6, w: rw, h: 0.3, fontSize: 13, bold: true, color: C.accent2 });
    s.addImage({ path: path.join(SHOTS, "springer_crop.png"), x: rx, y: 1.92, w: rw, h: rw / 5.93, altText: "Springer chapter page", objectName: id("shot-springer") });
    text(s, "Crossref API: metadata the publisher deposited", { x: rx, y: 3.1, w: rw, h: 0.3, fontSize: 13, bold: true, color: C.accent5 });
    s.addImage({ path: path.join(SHOTS, "crossref_crop.png"), x: rx, y: 3.42, w: rw, h: rw / 4.34, altText: "Crossref JSON record", objectName: id("shot-crossref") });
    text(s, "ORCID: Trautmann's Paderborn University employment entry", { x: rx, y: 4.92, w: rw, h: 0.3, fontSize: 13, bold: true, color: C.accent5 });
    s.addImage({ path: path.join(SHOTS, "orcid_crop.png"), x: rx, y: 5.25, w: rw, h: rw / 14.55, altText: "ORCID employment entry", objectName: id("shot-orcid") });
    s.addShape(S.rect, { x: rx, y: 5.25, w: rw, h: rw / 14.55, fill: { type: "none" }, line: { color: BORDER, width: 0.75 }, objectName: id("frame") });
    text(s, "Same paper, different answers: RIS says conference paper, Springer says conference paper, the KG says “other”. ORCID shows Paderborn only from 2023.", { x: rx, y: 5.85, w: rw, h: 0.95, fontSize: 14 });
  }
  s.addNotes("One 2008 paper as each source shows it. RIS and Springer agree it is a conference paper. Crossref has the series ISSN and both ISBNs. The knowledge graph calls it 'other', carries an ISSN that is really part of the ISBN, and lists Trautmann at Paderborn, where she only started in 2023 according to her ORCID record.");

  // ============================================================ 6 · How the sources connect
  s = content("How the sources connect", "Part 1 · The sources");
  {
    const y = 3.0, h = 1.0;
    box(s, "Researchers", 0.6, y, 2.0, h, C.accent5);
    box(s, "RIS UPB", 3.3, y, 2.6, h, C.accent1, C.background1, 16);
    box(s, "UPB knowledge graph", 6.6, y, 2.6, h, C.text2, C.background1, 16);
    box(s, "OpenAlex · ROR", 6.6, 1.45, 2.6, 0.85, C.accent5);
    box(s, "Crossref · ORCID · Unpaywall · publisher pages", 9.9, y, 2.8, h, C.accent5, C.background1, 13);
    arrow(s, 2.6, y + h / 2, 3.3, y + h / 2);
    text(s, "enter", { x: 2.6, y: y + 0.08, w: 0.7, h: 0.3, fontSize: 12, align: "center", color: C.accent5 });
    arrow(s, 5.9, y + h / 2, 6.6, y + h / 2);
    text(s, "import", { x: 5.9, y: y + 0.08, w: 0.7, h: 0.3, fontSize: 12, align: "center", color: C.accent5 });
    arrow(s, 7.9, 2.3, 7.9, 3.0);
    text(s, "adds topics, author IDs, affiliations", { x: 8.05, y: 2.4, w: 3.0, h: 0.5, fontSize: 12, color: C.accent5 });
    text(s, "Our tools", { x: 0.6, y: 4.55, w: 3, h: 0.35, fontSize: 16, bold: true, color: C.accent2 });
    const tools = [
      ["ris-gaps", "Reads RIS and lists what is missing, using the KG's paper schema as the checklist"],
      ["ris-fill", "Fills RIS gaps from Crossref, OpenAlex, ORCID and the web, with a source for every value"],
      ["ris-kg-audit", "Compares the KG with the published paper and reports confirmed errors"],
    ];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.13;
      s.addShape(S.roundRect, { x, y: 4.95, w: 3.83, h: 1.75, rectRadius: 0.12, fill: { color: C.background1 }, line: { color: C.accent2, width: 1.5 }, objectName: id("tool") });
      text(s, tools[i][0], { x: x + 0.25, y: 5.1, w: 3.3, h: 0.4, fontSize: 17, bold: true, fontFace: "Courier New", color: C.accent2 });
      text(s, tools[i][1], { x: x + 0.25, y: 5.55, w: 3.35, h: 1.05, fontSize: 14 });
    }
  }
  s.addNotes("Researchers enter publications into RIS. The DICE group imports RIS into the knowledge graph and enriches it from OpenAlex and ROR: research topics, author identifiers and institutions. Our three tools sit around this: ris-gaps finds gaps, ris-fill fills them with sources, ris-kg-audit checks the graph against the version of record.");

  // ============================================================ 7 · What RIS holds
  s = content("What RIS holds about a paper", "Part 1 · The sources");
  {
    const labels = ["Title · year · authors", "Venue", "Pages", "Abstract", "DOI", "Publisher place", "Publisher", "Editors", "ISBN", "Volume", "Issue", "ISSN", "Keywords", "Open-access flag", "Author affiliation"];
    const values = [100, 99, 95, 94, 74, 65, 52, 42, 38, 38, 17, 7, 5, 0, 0];
    s.addChart(pres.ChartType.bar, [{ name: "Records with the field", labels, values }], {
      x: 0.5, y: 1.3, w: 7.6, h: 5.6, barDir: "bar", catAxisOrientation: "maxMin", chartColors: [T.accent1], barGapWidthPct: 35,
      showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '0"%"', dataLabelFontSize: 12, dataLabelColor: T.dk1, dataLabelFontFace: "+mn-lt",
      catAxisLabelFontSize: 13, catAxisLabelColor: T.dk1, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
      valAxisHidden: true, valAxisMaxVal: 115, valAxisMinVal: 0, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false,
      showTitle: true, title: "Share of 110 Trautmann records that have each field", titleFontSize: 14, titleColor: T.dk1, titleFontFace: "+mn-lt",
    });
    card(s, 8.5, 1.45, 4.2, 5.35);
    await iconCircle(s, fa.FaUserAlt, 8.8, 1.75, 0.6, C.accent1);
    text(s, "Per author, RIS stores only", { x: 9.55, y: 1.85, w: 3.0, h: 0.4, fontSize: 17, bold: true, color: C.text2 });
    text(s, [
      { text: "Name", options: { bullet: true, breakLine: true } },
      { text: "RIS person id: 140 of 465 authors (UPB members today)", options: { bullet: true, breakLine: true } },
      { text: "ORCID: 131 of 465 authors", options: { bullet: true, breakLine: true } },
      { text: "No affiliation field at all", options: { bullet: true, bold: true, color: C.accent3 } },
    ], { x: 8.8, y: 2.6, w: 3.7, h: 2.3, fontSize: 14, paraSpaceAfter: 6 });
    text(s, "Also never filled in this sample: peer-reviewed flag, full-text link, e-ISSN.", { x: 8.8, y: 5.2, w: 3.7, h: 0.9, fontSize: 14, color: C.accent5 });
  }
  s.addNotes("Coverage of each field across the 110 RIS records we downloaded for Heike Trautmann. Bibliographic basics are nearly always there; keywords, ISSN and issue rarely; there is no affiliation field, so the knowledge graph has to get affiliations elsewhere.");

  // ============================================================ 8 · Section: missing
  pres.addSection({ title: "Part 2 · What is missing" });
  section("Part 2", "What is missing, and what is wrong", "Gaps in RIS, and errors the knowledge graph adds on top", "Part 2 · What is missing");

  // ============================================================ 9 · RIS gaps
  s = content("Most RIS records miss required fields", "Part 2 · What is missing");
  {
    const labels = ["Landing-page URL", "Open-access status", "Keywords", "Peer-reviewed flag", "DOI", "Publisher", "ISSN", "Author affiliation", "Author ORCID"];
    const values = [100, 100, 94, 89, 24, 23, 21, 100, 73];
    s.addChart(pres.ChartType.bar, [{ name: "Missing", labels, values }], {
      x: 0.5, y: 1.3, w: 8.0, h: 5.5, barDir: "bar", catAxisOrientation: "maxMin", chartColors: [T.accent3], barGapWidthPct: 35,
      showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '0"%"', dataLabelFontSize: 12, dataLabelColor: T.dk1, dataLabelFontFace: "+mn-lt",
      catAxisLabelFontSize: 13, catAxisLabelColor: T.dk1, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
      valAxisHidden: true, valAxisMaxVal: 115, valAxisMinVal: 0, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false,
      showTitle: true, title: "Missing in the first 100 Trautmann records (authors: of 440 author entries)", titleFontSize: 14, titleColor: T.dk1, titleFontFace: "+mn-lt",
    });
    const stats = [["3 of 100", "records have every required field"], ["0.84", "average completeness of required fields"], ["440 of 440", "author entries without an affiliation"]];
    for (let i = 0; i < 3; i++) {
      const y = 1.5 + i * 1.8;
      card(s, 8.9, y, 3.8, 1.55);
      text(s, stats[i][0], { x: 9.15, y: y + 0.15, w: 3.4, h: 0.75, fontSize: 36, bold: true, fontFace: THEME.headFontFace, color: C.accent3 });
      text(s, stats[i][1], { x: 9.15, y: y + 0.92, w: 3.4, h: 0.5, fontSize: 14 });
    }
  }
  s.addNotes("From the ris-gaps report on the first 100 RIS records for Heike Trautmann. Keywords, DOI, publisher and ISSN are the main required gaps; URL and open-access status are missing everywhere; no author has an affiliation.");

  // ============================================================ 10 · KG adds errors
  s = content("The knowledge graph adds errors of its own", "Part 2 · What is missing");
  {
    const rows = [
      [fa.FaUserTie, "Affiliations stored per person, not per paper", "Every paper inherits the author's current institution. Trautmann's 2006 Dortmund papers show Paderborn."],
      [fa.FaTags, "Conference papers typed as “other”", "RIS says conference; the KG says “Sonstiger Publikationstyp”. About 12,000 KG papers have this type."],
      [fa.FaBarcode, "ISSNs made from ISBN fragments", "ISBN 978-3-540-87700-4 becomes the invalid ISSN 54087700."],
      [fa.FaClone, "Duplicates", "The same paper twice, editors twice, DOIs stored twice in different letter case."],
    ];
    for (let i = 0; i < rows.length; i++) {
      const y = 1.5 + i * 1.35;
      await iconCircle(s, rows[i][0], 0.6, y, 0.75, C.accent3);
      text(s, rows[i][1], { x: 1.6, y: y - 0.02, w: 10.9, h: 0.4, fontSize: 18, bold: true, color: C.text2 });
      text(s, rows[i][2], { x: 1.6, y: y + 0.4, w: 10.9, h: 0.6, fontSize: 15 });
    }
  }
  s.addNotes("These come from the audit in Part 4. They are not RIS problems: RIS has no affiliations, uses the correct type, and has only the ISBN. They are introduced when the knowledge graph is built.");

  // ============================================================ 11 · Goal
  s = content("The goal", "Part 2 · What is missing");
  {
    text(s, "Every field filled from a citable source, or honestly marked as missing", { x: 0.6, y: 1.25, w: 12.1, h: 0.5, fontSize: 20, italic: true, color: C.accent1 });
    const goals = [
      [fa.FaPuzzlePiece, C.accent1, "Fill", "Fill every gap from free databases first, and from the web only where they fall short."],
      [fa.FaCheckDouble, C.accent4, "Verify", "An independent agent re-opens every source before a value counts as filled."],
      [fa.FaClipboardList, C.accent2, "Track", "A per-field record: present, filled (database or web), needs review, still missing. Plus stats."],
      [fa.FaBalanceScale, C.accent3, "Audit", "Check the knowledge graph against the published paper and report confirmed errors."],
    ];
    for (let i = 0; i < 4; i++) {
      const x = 0.6 + i * 3.08;
      card(s, x, 2.0, 2.85, 3.7);
      await iconCircle(s, goals[i][0], x + 0.3, 2.3, 0.7, goals[i][1]);
      text(s, goals[i][2], { x: x + 0.3, y: 3.15, w: 2.3, h: 0.45, fontSize: 20, bold: true, fontFace: THEME.headFontFace, color: C.text2 });
      text(s, goals[i][3], { x: x + 0.3, y: 3.7, w: 2.3, h: 1.9, fontSize: 14 });
    }
    chip(s, "Never invent a value", 0.6, 6.15, 3.0, C.text2);
    chip(s, "Never write to RIS", 3.8, 6.15, 3.0, C.text2);
    chip(s, "Every value keeps its source URL and quote", 7.0, 6.15, 5.7, C.text2);
  }
  s.addNotes("Four goals. The rules matter as much as the goals: values are copied from sources, never generated; the tools only produce files for review; and every value carries a source URL and a quote so anyone can check it.");

  // ============================================================ 12 · Section: what we do
  pres.addSection({ title: "Part 3 · What we are doing" });
  section("Part 3", "What we are doing", "Two pipelines: fill the gaps in RIS, and audit the knowledge graph", "Part 3 · What we are doing");

  // ============================================================ 13 · Pipeline 1
  s = content("Pipeline 1 · Fill gaps: databases first, agents for the rest", "Part 3 · What we are doing");
  {
    const w = 2.75, h = 1.12, gap = 0.37, ys = [1.35, 2.85, 4.35];
    const xs = [0.6, 0.6 + w + gap, 0.6 + 2 * (w + gap), 0.6 + 3 * (w + gap)];
    const steps = [
      ["1 · Match the paper", "OpenAlex + Crossref; title, year, author", C.accent1, 0, 0],
      ["2 · Free databases", "Crossref, OpenAlex, Unpaywall, ORCID", C.accent1, 1, 0],
      ["3 · Good enough?", "what is left goes to the web; optional: required fields only", C.accent1, 2, 0],
      ["4 · Researcher agent", "web search, verbatim quote, source URL", C.accent2, 3, 0],
      ["5 · Format checks", "DOI resolves; ISSN, ISBN, ORCID check digits", C.accent1, 3, 1],
      ["6 · Verifier agent", "fresh context, re-opens every source", C.accent2, 2, 1],
      ["7 · Two-source rule", "2 independent kinds of source must agree", C.accent1, 1, 1],
      ["8 · Publisher PDF", "downloaded over the UPB VPN, title checked", C.accent1, 0, 1],
      ["9 · Tie-break agent", "reads only the PDF or the publisher page", C.accent2, 0, 2],
      ["10 · Review list + Excel", "every value with its source; PDF link", C.accent1, 1, 2],
    ];
    for (const st of steps) {
      s.addText([{ text: st[0], options: { bold: true, fontSize: 14, breakLine: true } }, { text: st[1], options: { fontSize: 12 } }],
        { shape: S.roundRect, rectRadius: 0.1, x: xs[st[3]], y: ys[st[4]], w, h, fill: { color: st[2] }, line: { color: st[2] }, color: C.background1, align: "center", valign: "middle",
          margin: 6, isTextBox: true, shadow: shadow(), objectName: id("step") });
    }
    for (let i = 0; i < 3; i++) arrow(s, xs[i] + w, ys[0] + h / 2, xs[i + 1], ys[0] + h / 2);
    arrow(s, xs[3] + w / 2, ys[0] + h, xs[3] + w / 2, ys[1]);
    for (let i = 3; i > 0; i--) arrow(s, xs[i], ys[1] + h / 2, xs[i - 1] + w, ys[1] + h / 2);
    arrow(s, xs[0] + w / 2, ys[1] + h, xs[0] + w / 2, ys[2]);
    arrow(s, xs[0] + w, ys[2] + h / 2, xs[1], ys[2] + h / 2);
    text(s, "Run it all with /fill-gaps in Claude Code. Agents run one after another; every step writes files, so a run can stop and resume.",
      { x: xs[2], y: ys[2] + 0.05, w: 2 * w + gap, h: h, fontSize: 13, color: C.accent5, valign: "middle" });
    s.addShape(S.roundRect, { x: 0.6, y: 6.45, w: 0.35, h: 0.3, rectRadius: 0.05, fill: { color: C.accent1 }, line: { color: C.accent1 }, objectName: id("legend") });
    text(s, "Python, no AI, free", { x: 1.05, y: 6.44, w: 3.0, h: 0.32, fontSize: 13, valign: "middle" });
    s.addShape(S.roundRect, { x: 4.2, y: 6.45, w: 0.35, h: 0.3, rectRadius: 0.05, fill: { color: C.accent2 }, line: { color: C.accent2 }, objectName: id("legend") });
    text(s, "Claude Code agent, runs on the Pro plan", { x: 4.65, y: 6.44, w: 4.5, h: 0.32, fontSize: 13, valign: "middle" });
  }
  s.addNotes("Steps 1 to 6 find and check candidate values. Step 7 is the rule that two independent kinds of source must agree. Where they do not, step 8 downloads the publisher's PDF over the UPB VPN and step 9 lets an agent read only that PDF or the publisher page. Everything still unsettled ends in a review list and the Excel file, each value with its source.");

  // ============================================================ 13b · Two-source rule
  s = content("The two-source rule: when is a value accepted?", "Part 3 · What we are doing");
  {
    const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
    const fam = [
      [hdr("Kind of source"), hdr("Examples")],
      ["Free APIs", "Crossref, OpenAlex, Unpaywall: each counts once (doi.org = Crossref's record)"],
      ["Version of record", "publisher page, the paper's PDF"],
      ["ORCID", "the person's own works list"],
      ["Index / repository", "dblp, arXiv, university repository"],
      [{ text: "Not counted", options: { color: C.accent3, bold: true } }, "an ORCID found by name search only"],
    ];
    s.addTable(fam, { x: 0.6, y: 1.4, w: 6.3, colW: [2.1, 4.2], fontSize: 13, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.75, color: BORDER }, rowH: 0.52, margin: 0.07, objectName: id("table") });
    const flow = [
      ["2+ sources agree", "accepted", C.accent4],
      ["No majority → publisher page / PDF shows it, nothing contradicts", "accepted (from the paper)", C.accent4],
      ["Only one source", "human review", C.accent2],
      ["Sources disagree (the paper's value is listed first)", "human review", C.accent2],
      ["Found nowhere", "human review", C.accent3],
    ];
    text(s, "Decision", { x: 7.3, y: 1.35, w: 5.4, h: 0.4, fontSize: 18, bold: true, color: C.text2 });
    for (let i = 0; i < flow.length; i++) {
      const y = 1.85 + i * 0.86;
      card(s, 7.3, y, 5.4, 0.74);
      text(s, flow[i][0], { x: 7.45, y: y + 0.06, w: 3.1, h: 0.62, fontSize: 12, valign: "middle" });
      chip(s, flow[i][1], 10.6, y + 0.19, 1.95, flow[i][2]);
    }
    card(s, 0.6, 4.75, 6.3, 1.5);
    await iconCircle(s, fa.FaShieldAlt, 0.85, 4.95, 0.6, C.accent1);
    text(s, [
      { text: "Code checks the agent, too", options: { bold: true, breakLine: true } },
      { text: "A publisher page must be on the paper's own publisher site (from the DOI). A PDF must download and contain the title. The quoted text must contain the value." },
    ], { x: 1.65, y: 4.9, w: 5.1, h: 1.25, fontSize: 13 });
  }
  s.addNotes("Since 29 October each source counts once, so Crossref and OpenAlex agreeing is two sources. A value is accepted when two sources agree, or when the paper itself shows it and nothing contradicts it. Everything else goes to a person, with the paper's value listed first.");

  // ============================================================ 13c · VPN PDFs
  s = content("Publisher PDFs over the UPB VPN", "Part 3 · What we are doing");
  {
    const steps = [
      [fa.FaLink, "PDF link from the DOI", "Springer, IEEE, ACM, Taylor & Francis, Wiley, plus Crossref's PDF links"],
      [fa.FaNetworkWired, "Download on this Mac", "the VPN gives a university IP: licensed PDFs work, no login needed"],
      [fa.FaCheckDouble, "Is it this paper?", "title on the first pages; old scans only from the DOI link"],
      [fa.FaFilePdf, "Agent reads the PDF", "first page: authors and affiliations as printed"],
    ];
    for (let i = 0; i < 4; i++) {
      const x = 0.6 + i * 3.1;
      card(s, x, 1.4, 2.85, 2.55);
      await iconCircle(s, steps[i][0], x + 0.25, 1.6, 0.6, C.accent1);
      text(s, steps[i][1], { x: x + 0.25, y: 2.35, w: 2.4, h: 0.45, fontSize: 15, bold: true, color: C.text2 });
      text(s, steps[i][2], { x: x + 0.25, y: 2.85, w: 2.4, h: 1.0, fontSize: 12 });
      if (i < 3) arrow(s, x + 2.85, 2.67, x + 3.1, 2.67);
    }
    const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
    const rows = [
      [hdr("RIS 46421 · Tiwari's affiliation"), hdr("Value"), hdr("Status")],
      ["Before: OpenAlex only (IEEE page blocked the agent)", "Cranfield University, UK", { text: "human review", options: { color: C.accent2, bold: true } }],
      ["After: IEEE PDF over the VPN (2007 scan)", "Cranfield University, UK", { text: "accepted: OpenAlex + paper", options: { color: C.accent4, bold: true } }],
    ];
    s.addTable(rows, { x: 0.6, y: 4.25, w: 8.3, colW: [4.0, 2.3, 2.0], fontSize: 12, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.75, color: BORDER }, rowH: 0.5, margin: 0.07, objectName: id("table") });
    card(s, 9.2, 4.25, 3.5, 2.0);
    text(s, [
      { text: "Rules", options: { bold: true, breakLine: true } },
      { text: "No passwords stored anywhere", options: { bullet: true, breakLine: true } },
      { text: "Max. 10 PDFs per run, 5 s apart (publisher licences forbid bulk downloads)", options: { bullet: true, breakLine: true } },
      { text: "PDFs stay on this Mac, never in git", options: { bullet: true } },
    ], { x: 9.4, y: 4.4, w: 3.15, h: 1.75, fontSize: 12 });
  }
  s.addNotes("Publisher pages often block automated reading, but over the UPB VPN the library's licences let us download the PDF itself. The download runs locally, needs no password, and is deliberately slow. Example: Tiwari's 2007 affiliation was only in OpenAlex; the scanned IEEE paper now confirms it.");

  // ============================================================ 14 · Example fill
  s = content("Example: filling the gaps of one paper", "Part 3 · What we are doing");
  {
    text(s, "RIS 46299 · “Pflacco: Feature-Based Landscape Analysis…”, Evolutionary Computation 32(3)", { x: 0.6, y: 1.18, w: 12.1, h: 0.32, fontSize: 14, italic: true, color: C.accent5 });
    const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
    const ok = (t) => ({ text: t, options: { color: C.accent4, bold: true } });
    const rows = [
      [hdr("Missing field"), hdr("Value found"), hdr("Source"), hdr("Check")],
      ["Volume", "32", "Crossref = OpenAlex", ok("accepted: databases agree")],
      ["Issue", "3", "Crossref = OpenAlex", ok("spot-checked ✓")],
      ["Publisher", "MIT Press", "Crossref", ok("verified ✓")],
      ["ORCID (R. P. Prager)", "0000-0003-1237-4248", "Crossref", ok("verified ✓")],
      ["Keywords", "exploratory landscape analysis, Python, fitness landscape, …", "University of Münster page (MIT Press blocked the agent)", { text: "verified ✓ · needs your review", options: { color: C.accent2, bold: true } }],
      ["Landing page", "doi.org/10.1162/evco_a_00341", "DOI", ok("accepted")],
      ["Peer-reviewed flag", "—", "no explicit statement found", { text: "still missing", options: { color: C.accent3, bold: true } }],
    ];
    s.addTable(rows, { x: 0.6, y: 1.65, w: 12.1, colW: [2.3, 4.0, 3.4, 2.4], fontSize: 14, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.75, color: BORDER }, rowH: 0.6, margin: 0.08, objectName: id("table") });
  }
  s.addNotes("A real example from the pilot. Most values came from Crossref. Keywords needed the researcher agent, and because the publisher page blocked it, the source is the university page, which is why it is flagged for review. The peer-reviewed flag stays missing because no page states it.");

  // ============================================================ 15 · Pilot results
  s = content("Pilot on 5 papers: 55 of 61 gaps filled", "Part 3 · What we are doing");
  {
    s.addChart(pres.ChartType.doughnut, [{ name: "Gaps", labels: ["Filled from free databases", "Filled by web search", "Still missing"], values: [42, 13, 6] }], {
      x: 0.5, y: 1.3, w: 6.0, h: 5.5, holeSize: 58, chartColors: [T.accent1, T.accent2, BORDER],
      showValue: true, showPercent: false, dataLabelColor: T.dk1, dataLabelFontSize: 14, dataLabelFontFace: "+mn-lt",
      showLegend: true, legendPos: "b", legendFontSize: 13, legendFontFace: "+mn-lt", legendColor: T.dk1,
      showTitle: true, title: "61 gaps in 5 papers", titleFontSize: 14, titleColor: T.dk1, titleFontFace: "+mn-lt",
    });
    const stats = [["0.81 → 0.99", "average completeness of required fields"], ["4 of 5", "papers now complete on required fields"], ["10 of 10", "planted errors caught by the verifier"]];
    for (let i = 0; i < 3; i++) {
      const y = 1.45 + i * 1.45;
      text(s, stats[i][0], { x: 7.0, y, w: 5.7, h: 0.75, fontSize: 36, bold: true, fontFace: THEME.headFontFace, color: C.accent1 });
      text(s, stats[i][1], { x: 7.0, y: y + 0.75, w: 5.7, h: 0.4, fontSize: 14 });
    }
    card(s, 7.0, 5.85, 5.7, 0.95);
    text(s, "Still missing: peer-reviewed flag ×4, one abstract, one volume. Needs review: 4 ORCIDs matched by name only.", { x: 7.2, y: 5.95, w: 5.3, h: 0.8, fontSize: 14 });
  }
  s.addNotes("Results of the first run on five papers. The free databases did most of the work; web search added keywords, series volumes, an abstract and some ORCIDs. The six still-missing values are honest gaps, not failures.");

  // ============================================================ 16 · Verifier test
  s = content("We tested the verifier with 10 planted errors", "Part 3 · What we are doing");
  {
    text(s, "Wrong values were mixed in with 10 known-good ones. The verifier was not told.", { x: 0.6, y: 1.2, w: 12.1, h: 0.35, fontSize: 15, color: C.accent5 });
    const rej = { text: "rejected", options: { color: C.accent4, bold: true } };
    const unc = { text: "uncertain", options: { color: C.accent2, bold: true } };
    const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
    const left = [[hdr("Planted error"), hdr("Verdict")], ["Wrong LNCS volume (13988)", rej], ["Wrong journal issue", rej], ["Another person's ORCID", rej], ["Keywords with an invented term", rej], ["Reworded abstract", rej]];
    const right = [[hdr("Planted error"), hdr("Verdict")], ["Current, not printed, affiliation", rej], ["ISSN of a different journal", rej], ["Wrong open-access status", rej], ["DOI of a different paper", unc], ["Correct keywords, ResearchGate source", unc]];
    const opts = (x) => ({ x, y: 1.75, w: 5.9, colW: [4.3, 1.6], fontSize: 14, color: C.text1, valign: "middle", border: { type: "solid", pt: 0.75, color: BORDER }, rowH: 0.55, margin: 0.08, objectName: id("table") });
    s.addTable(left, opts(0.6));
    s.addTable(right, opts(6.8));
    card(s, 0.6, 5.35, 12.1, 1.4);
    await iconCircle(s, fa.FaCheckDouble, 0.9, 5.6, 0.85, C.accent4);
    text(s, [
      { text: "None of the 10 errors would have been filled. ", options: { bold: true, breakLine: true } },
      { text: "Known-good values: 10 of 10 verified, no false rejections. Weakness: when unsure, it says “uncertain” instead of rejecting." },
    ], { x: 2.0, y: 5.55, w: 10.5, h: 1.05, fontSize: 15, valign: "middle" });
  }
  s.addNotes("To trust the verifier we planted ten wrong values. Eight were rejected and two marked uncertain, so none would have been accepted. The two uncertain ones show it can be too lenient, which is the next fix.");

  // ============================================================ 16b · Run 2
  s = content("Run 2: Heike Trautmann's 5 oldest papers (2006–2008)", "Part 3 · What we are doing");
  {
    s.addChart(pres.ChartType.bar, [
      { name: "Accepted", labels: ["46423 (2006)", "46421 (2007)", "46420 (2008)", "46422 (2006)", "46419 (2008)"], values: [5, 7, 8, null, null] },
      { name: "Human review", labels: ["46423 (2006)", "46421 (2007)", "46420 (2008)", "46422 (2006)", "46419 (2008)"], values: [3, 3, 4, 8, 10] },
    ], {
      x: 0.5, y: 1.3, w: 7.0, h: 5.0, barDir: "bar", barGrouping: "stacked", catAxisOrientation: "maxMin", chartColors: [T.accent4, T.accent2], barGapWidthPct: 45,
      showValue: true, dataLabelFontSize: 13, dataLabelColor: T.lt1, dataLabelFontFace: "+mn-lt", dataLabelFormatCode: "0;;;",
      catAxisLabelFontSize: 13, catAxisLabelColor: T.dk1, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
      valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" },
      showLegend: true, legendPos: "b", legendFontSize: 13, legendFontFace: "+mn-lt", legendColor: T.dk1,
      showTitle: true, title: "Missing values per paper (required fields only)", titleFontSize: 14, titleColor: T.dk1, titleFontFace: "+mn-lt",
    });
    const stats = [["20 of 48", "values accepted (18 before the PDFs)"], ["3 of 5", "papers with a publisher PDF over the VPN"]];
    for (let i = 0; i < 2; i++) {
      const y = 1.4 + i * 1.35;
      text(s, stats[i][0], { x: 7.9, y, w: 4.8, h: 0.7, fontSize: 34, bold: true, fontFace: THEME.headFontFace, color: C.accent1 });
      text(s, stats[i][1], { x: 7.9, y: y + 0.72, w: 4.8, h: 0.4, fontSize: 14 });
    }
    card(s, 7.9, 4.25, 4.8, 1.9);
    text(s, [
      { text: "Why so much review?", options: { bold: true, breakLine: true } },
      { text: "46422 and 46419 have no DOI and no full text online.", options: { bullet: true, breakLine: true } },
      { text: "Co-author ORCIDs match by name only.", options: { bullet: true, breakLine: true } },
      { text: "Springer's keywords are machine-made; the papers print none.", options: { bullet: true } },
    ], { x: 8.1, y: 4.4, w: 4.45, h: 1.65, fontSize: 13 });
  }
  s.addNotes("Second run, on the oldest papers, with web search for required fields only. Papers with a DOI and a publisher PDF are mostly settled; the two without a DOI are not findable online and need a person. The verifier also rejected one wrong volume.");

  // ============================================================ 16c · Proposed source rule
  // Rule set by the user on 2026-10-29 and built the same day. Stats from Crossref/OpenAlex for the 15 papers in heike-tested-papers.xlsx.
  const hdrCell = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
  const reach = { yes: ["yes", C.accent4], often1: ["often 1", C.accent2], no: ["no", C.accent3], always: ["always review", C.accent3] };
  const srcRow = (col, apis, n, other, r) => [col, apis, { text: n, options: { align: "center" } }, other,
    { text: reach[r][0], options: { bold: true, color: reach[r][1] } }];

  s = content("New rule: every source counts once", "Part 3 · What we are doing");
  {
    const rules = [
      [fa.FaDatabase, "Each source counts once", "Crossref, OpenAlex, Unpaywall, ORCID API, publisher page / PDF, dblp. doi.org returns Crossref's own record, so it only counts for the landing-page URL."],
      [fa.FaCheckDouble, "RIS value: check against 2 others", "RIS holds the original. Title, year and authors are always compared with Crossref and OpenAlex."],
      [fa.FaPlusCircle, "Missing in RIS: 2 must agree", "A new value needs at least 2 sources with the same value."],
      [fa.FaUserCheck, "Otherwise: human review", "If sources disagree, or only 1 source could be checked. Same rules for the Authors sheet."],
    ];
    for (let i = 0; i < 4; i++) {
      const y = 1.4 + i * 1.2;
      card(s, 0.6, y, 7.6, 1.05);
      await iconCircle(s, rules[i][0], 0.8, y + 0.22, 0.6, C.accent1);
      text(s, [
        { text: rules[i][1], options: { bold: true, breakLine: true, color: C.text2 } },
        { text: rules[i][2] },
      ], { x: 1.6, y: y + 0.1, w: 6.45, h: 0.9, fontSize: 13, valign: "middle" });
    }
    card(s, 8.6, 1.4, 4.1, 3.1, C.background2);
    text(s, [
      { text: "What changes", options: { bold: true, breakLine: true, color: C.text2 } },
      { text: "Title, year and authors are checked for every paper, not only when missing.", options: { bullet: true, breakLine: true } },
      { text: "DOI, ISSN, volume, issue, pages, venue and type can be accepted from the APIs alone.", options: { bullet: true, breakLine: true } },
      { text: "Keywords, editors, ISBN and affiliations still need the publisher page or PDF.", options: { bullet: true, breakLine: true } },
      { text: "Trade-off: OpenAlex copies most fields from Crossref, so a wrong publisher deposit can pass with 2 agreeing sources.", options: { bullet: true, color: C.accent3 } },
    ], { x: 8.8, y: 1.55, w: 3.75, h: 2.85, fontSize: 13, paraSpaceAfter: 6 });
    text(s, "In use since 2026-10-29 · Excel rebuilt with it", { x: 0.6, y: 6.35, w: 7, h: 0.35, fontSize: 12, italic: true, color: C.accent5 });
  }
  s.addNotes("Until now Crossref, OpenAlex, doi.org and Unpaywall counted as one source, because they mostly copy the publisher's Crossref deposit. The new rule, in use since 29 October, counts each free API on its own and treats RIS as the original that has to be confirmed by two other sources.");

  s = content("Which source can give each Papers column?", "Part 3 · What we are doing");
  {
    const rows = [
      [hdrCell("Column"), hdrCell("Free APIs (each counts 1)"), hdrCell("APIs"), hdrCell("Other sources"), hdrCell("2 from APIs alone?")],
      srcRow("Title *", "Crossref, OpenAlex, Unpaywall†", "2–3", "publisher page / PDF, dblp", "yes"),
      srcRow("Year *", "Crossref, OpenAlex, Unpaywall†", "2–3", "publisher page / PDF, dblp", "yes"),
      srcRow("Authors *", "Crossref, OpenAlex, Unpaywall†", "2–3", "publisher page / PDF, dblp", "yes"),
      srcRow("Editors *", "Crossref", "1", "publisher page / PDF, dblp", "no"),
      srcRow("DOI *", "Crossref, OpenAlex", "2", "publisher page / PDF", "yes"),
      srcRow("Venue *", "Crossref, OpenAlex (not for LNCS: it names the series)", "1–2", "publisher page / PDF, dblp", "often1"),
      srcRow("ISSN *", "Crossref, OpenAlex, Unpaywall†", "2–3", "journal page", "yes"),
      srcRow("ISBN *", "Crossref", "1", "publisher book page, dblp", "no"),
      srcRow("Volume / Issue *", "Crossref, OpenAlex", "2", "publisher page / PDF, dblp", "yes"),
      srcRow("First / last page *", "Crossref, OpenAlex", "2", "publisher page / PDF, dblp", "yes"),
      srcRow("Number of pages", "derived from the pages", "2", "PDF", "yes"),
      srcRow("Publisher *", "Crossref, Unpaywall†", "2", "publisher page", "yes"),
      srcRow("Publisher place", "Crossref (rarely filled)", "0–1", "book front matter (PDF)", "no"),
      srcRow("Language *", "OpenAlex†, Crossref† (sometimes)", "1–2", "publisher page / PDF", "often1"),
      srcRow("Abstract *", "Crossref, OpenAlex", "2", "publisher page / PDF, arXiv", "yes"),
      srcRow("Keywords *", "none (OpenAlex keywords are machine-made)", "0", "publisher page / PDF", "always"),
      srcRow("Landing-page URL", "doi.org, OpenAlex", "2", "publisher page", "yes"),
      srcRow("Open-access status", "Unpaywall, OpenAlex", "2", "publisher page", "yes"),
      srcRow("Peer-reviewed flag", "none", "0", "publisher page, dblp", "no"),
      srcRow("Edition", "Crossref† (books, rare)", "0–1", "publisher page / PDF", "no"),
      srcRow("Publication type *", "Crossref†, OpenAlex†", "2", "publisher page, dblp", "yes"),
    ];
    s.addTable(rows, { x: 0.6, y: 1.3, w: 12.1, colW: [2.2, 3.9, 0.8, 3.2, 2.0], fontSize: 11, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.5, color: BORDER }, rowH: 0.245, margin: [0.02, 0.06, 0.02, 0.06], objectName: id("table") });
    text(s, "* required field   † the API has it, the code does not read it yet   Other sources: an agent fetches the publisher page from the DOI (no web search); web search only without a DOI",
      { x: 0.6, y: 6.68, w: 12.1, h: 0.3, fontSize: 10, color: C.accent5 });
  }
  s.addNotes("For each Excel column: which free APIs have the value, how many independent API sources that makes, and what else could confirm it. Green means the APIs alone can reach two sources; red means the publisher page or PDF is always needed.");

  s = content("Authors sheet, and what the APIs really had (15 papers)", "Part 3 · What we are doing");
  {
    const rows = [
      [hdrCell("Column"), hdrCell("Free APIs (each counts 1)"), hdrCell("APIs"), hdrCell("Other sources"), hdrCell("2 from APIs alone?")],
      srcRow("Author name *", "Crossref, OpenAlex, ORCID record†", "2–3", "publisher page / PDF", "yes"),
      srcRow("ORCID *", "Crossref, OpenAlex, ORCID API (works list)", "3", "publisher page / PDF", "yes"),
      srcRow("Affiliation at publication *", "OpenAlex, Crossref (rarely filled)", "1–2", "publisher page / PDF", "often1"),
    ];
    s.addTable(rows, { x: 0.6, y: 1.3, w: 12.1, colW: [2.6, 3.9, 0.8, 2.8, 2.0], fontSize: 12, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.5, color: BORDER }, rowH: 0.36, margin: [0.03, 0.07, 0.03, 0.07], objectName: id("table") });
    const stats = [
      ["0 of 15", "papers with editors in Crossref, not even the Springer LNCS proceedings"],
      ["5 of 11", "papers that need an ISBN have none in Crossref (3 IEEE proceedings, 2 not in Crossref)"],
      ["0 of 15", "papers with keywords in RIS (13 of all 156 Trautmann records have them)"],
      ["4 of 41", "authors with an affiliation in both Crossref and OpenAlex"],
      ["31 of 41", "authors with an affiliation in OpenAlex only"],
      ["6 of 41", "authors with no affiliation in either (46416, 46419, 46422 · 2007–2009)"],
    ];
    for (let i = 0; i < 6; i++) {
      const x = 0.6 + (i % 3) * 4.1, y = 3.15 + Math.floor(i / 3) * 1.6;
      card(s, x, y, 3.9, 1.4);
      text(s, stats[i][0], { x: x + 0.2, y: y + 0.12, w: 3.5, h: 0.55, fontSize: 28, bold: true, fontFace: THEME.headFontFace, color: i < 3 || i === 5 ? C.accent3 : C.accent1 });
      text(s, stats[i][1], { x: x + 0.2, y: y + 0.7, w: 3.5, h: 0.62, fontSize: 12 });
    }
    text(s, "15 distinct papers (the Excel's 20 rows include 46419–46423 twice) · Crossref and OpenAlex checked 2026-10-29; papers without a DOI matched by title and checked by hand",
      { x: 0.6, y: 6.5, w: 12.1, h: 0.4, fontSize: 10, color: C.accent5 });
  }
  s.addNotes("Under the proposed rule, editors and keywords can never reach two sources from the APIs: Crossref had no editors for any of the 15 papers and RIS had no keywords. Affiliations reach two API sources for only 4 of 41 authors, so the publisher page or the PDF over the VPN is what settles them.");

  // ============================================================ 17 · Pipeline 2
  pres.addSection({ title: "Part 4 · Auditing the knowledge graph" });
  s = content("Pipeline 2 · Audit the KG against the published paper", "Part 4 · Auditing the knowledge graph");
  {
    const steps = [
      ["1 · Knowledge graph", "SPARQL: 10 oldest Trautmann papers", C.text2],
      ["2 · Databases", "Crossref + OpenAlex values, each with source", C.accent1],
      ["3 · Researcher agent", "publisher page or PDF: authors, affiliations, abstract, keywords", C.accent2],
      ["4 · Compare", "match · mismatch · missing · unknown", C.accent1],
      ["5 · Verifier agent", "re-checks every claimed error", C.accent2],
      ["6 · Report", "CSV with source URL for every value", C.accent1],
    ];
    const w = 1.82, gap = 0.236, y = 1.55, h = 2.2;
    for (let i = 0; i < 6; i++) {
      const x = 0.6 + i * (w + gap);
      s.addText([{ text: steps[i][0], options: { bold: true, fontSize: 14, breakLine: true } }, { text: steps[i][1], options: { fontSize: 13 } }],
        { shape: S.roundRect, rectRadius: 0.1, x, y, w, h, fill: { color: steps[i][2] }, line: { color: steps[i][2] }, color: C.background1, align: "center", valign: "middle",
          margin: 7, isTextBox: true, shadow: shadow(), objectName: id("step") });
      if (i < 5) arrow(s, x + w, y + h / 2, x + w + gap, y + h / 2);
    }
    text(s, "Which source counts as the truth", { x: 0.6, y: 4.35, w: 8, h: 0.4, fontSize: 18, bold: true, color: C.text2 });
    const rank = [["Paper / publisher page", C.accent4, "the version of record"], ["Crossref", C.accent1, "deposited by the publisher"], ["OpenAlex", C.accent5, "fallback, flagged as weaker"]];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.13;
      box(s, rank[i][0], x, 4.9, 3.5, 0.75, rank[i][1], C.background1, 16);
      text(s, rank[i][2], { x, y: 5.75, w: 3.5, h: 0.35, fontSize: 13, align: "center", color: C.accent5 });
      if (i < 2) text(s, ">", { x: x + 3.5, y: 4.9, w: 0.63, h: 0.75, fontSize: 28, bold: true, align: "center", valign: "middle", color: C.accent5 });
    }
    text(s, "IEEE, Taylor & Francis and some journal sites blocked the agents, so some affiliations rest on OpenAlex. The VPN PDF download now fixes this (46421 confirmed by the IEEE PDF).", { x: 0.6, y: 6.3, w: 12.1, h: 0.4, fontSize: 13, color: C.accent5 });
  }
  s.addNotes("The audit takes the knowledge graph's own data, establishes the truth from the best available source, compares field by field, and has the verifier confirm every claimed error before it is reported. Ranking: paper first, Crossref second, OpenAlex only as a flagged fallback.");

  // ============================================================ 18 · Audit results
  s = content("KG audit: 26 confirmed errors in 10 papers", "Part 4 · Auditing the knowledge graph");
  {
    s.addChart(pres.ChartType.bar, [{ name: "Count", labels: ["Affiliation not as printed", "Wrong publication type", "Invalid ISSN", "Missing although known"], values: [17, 7, 2, 10] }], {
      x: 0.5, y: 1.3, w: 7.3, h: 5.0, barDir: "bar", catAxisOrientation: "maxMin", chartColors: [T.accent3, T.accent3, T.accent3, T.accent5], barGapWidthPct: 40,
      showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 14, dataLabelColor: T.dk1, dataLabelFontFace: "+mn-lt",
      catAxisLabelFontSize: 14, catAxisLabelColor: T.dk1, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
      valAxisHidden: true, valAxisMaxVal: 20, valAxisMinVal: 0, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false,
      showTitle: true, title: "Confirmed errors (red) and missing values (grey)", titleFontSize: 14, titleColor: T.dk1, titleFontFace: "+mn-lt",
    });
    text(s, "Not an error: “Taylor Francis” vs Crossref's “Informa UK”, the parent company (verifier rejected the claim).", { x: 0.6, y: 6.35, w: 7.2, h: 0.5, fontSize: 13, color: C.accent5 });
    const stats = [["174", "field checks with a known true value"], ["79%", "of them correct in the KG"]];
    for (let i = 0; i < 2; i++) {
      const y = 1.45 + i * 1.4;
      text(s, stats[i][0], { x: 8.3, y, w: 4.4, h: 0.75, fontSize: 40, bold: true, fontFace: THEME.headFontFace, color: C.accent1 });
      text(s, stats[i][1], { x: 8.3, y: y + 0.78, w: 4.4, h: 0.4, fontSize: 14 });
    }
    card(s, 8.3, 4.4, 4.4, 2.4);
    await iconCircle(s, fa.FaCheck, 8.55, 4.6, 0.55, C.accent4);
    text(s, "Correct on all 10 papers", { x: 9.25, y: 4.65, w: 3.3, h: 0.45, fontSize: 16, bold: true, color: C.text2 });
    text(s, "Title, year, DOI, author list, author ORCIDs (24 of 24), language, venue.", { x: 8.55, y: 5.3, w: 3.95, h: 1.3, fontSize: 14 });
  }
  s.addNotes("26 confirmed errors in 10 papers. Two thirds are affiliations. The core bibliographic data is right; the problems are in what the knowledge graph adds or maps.");

  // ============================================================ 19 · Trautmann example
  s = content("Example: Trautmann shown at UPB on her Dortmund papers", "Part 4 · Auditing the knowledge graph");
  {
    const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
    const kg = { text: "Paderborn · Münster", options: { color: C.accent3, bold: true } };
    const rows = [
      [hdr("Paper"), hdr("Year"), hdr("KG says"), hdr("Printed on the paper"), hdr("Source")],
      ["46423", "2006", kg, "Dept. of Computer-Aided Statistics, Univ. of Dortmund", "publisher page"],
      ["46421", "2007", kg, "Dortmund University", "paper PDF (VPN)"],
      ["46420", "2008", kg, "Dept. of Statistics, TU Dortmund", "publisher page"],
      ["46413", "2009", kg, "Faculty of Computer Science, TU Dortmund", "OpenAlex"],
      ["46414", "2009", kg, "Faculty of Statistics, TU Dortmund", "publisher page"],
      ["46415", "2009", kg, "Faculty of Statistics, TU Dortmund", "OpenAlex"],
      ["46417", "2009", kg, "TU Dortmund University", "Crossref"],
    ];
    s.addTable(rows, { x: 0.6, y: 1.45, w: 8.6, colW: [0.9, 0.8, 2.0, 3.4, 1.5], fontSize: 14, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.75, color: BORDER }, rowH: 0.58, margin: 0.07, objectName: id("table") });
    card(s, 9.5, 1.45, 3.2, 5.35);
    await iconCircle(s, fa.FaQuestion, 9.75, 1.7, 0.6, C.accent3);
    text(s, "Why", { x: 10.5, y: 1.78, w: 2.0, h: 0.45, fontSize: 18, bold: true, color: C.text2 });
    text(s, "The KG keeps one affiliation list per person: her current ones. Every paper she ever wrote inherits them.\n\nHer ORCID record shows Paderborn from 2023-10-01.\n\nAny count of “UPB papers” would include work done elsewhere.", { x: 9.75, y: 2.5, w: 2.75, h: 4.2, fontSize: 14 });
  }
  s.addNotes("All seven checkable papers print TU Dortmund; the knowledge graph shows Paderborn and Münster on all of them. This likely affects every UPB researcher who came from another university. The fix is to store affiliations per paper, which OpenAlex and Crossref provide.");

  // ============================================================ 20 · More examples
  s = content("More KG errors, with examples", "Part 4 · Auditing the knowledge graph");
  {
    const ex = [
      [fa.FaBarcode, "Invalid ISSN", "54087700 and 64201020 are pieces of the ISBNs (978-3-540-87700-4). The real series ISSN is 0302-9743."],
      [fa.FaHospital, "Wrong institution", "Naujoks → “Kreiskrankenhaus Gummersbach” (a hospital). Tiwari → “Oldham Council”."],
      [fa.FaUserFriends, "Two people merged", "One “Tobias Wagner” node carries 2 ORCIDs and 2 affiliations (Mainz and TU Wien)."],
      [fa.FaTags, "Wrong type", "RIS: conference. KG: “Sonstiger Publikationstyp” (other). About 12,000 KG papers have it."],
      [fa.FaClone, "Duplicates", "Paper 46422 exists twice; 9 editors appear twice; 3 DOIs are stored twice in different letter case."],
      [fa.FaQuestionCircle, "Questionable, from RIS", "ISSN 1941-0026 (the journal IEEE TEVC) on 3 CEC conference papers. Not proven wrong."],
    ];
    for (let i = 0; i < 6; i++) {
      const col = i % 3, row = Math.floor(i / 3);
      const x = 0.6 + col * 4.13, y = 1.45 + row * 2.75;
      card(s, x, y, 3.83, 2.5);
      await iconCircle(s, ex[i][0], x + 0.3, y + 0.3, 0.6, i === 5 ? C.accent2 : C.accent3);
      text(s, ex[i][1], { x: x + 1.05, y: y + 0.38, w: 2.6, h: 0.45, fontSize: 17, bold: true, color: C.text2 });
      text(s, ex[i][2], { x: x + 0.3, y: y + 1.1, w: 3.3, h: 1.3, fontSize: 14 });
    }
  }
  s.addNotes("Concrete examples behind the numbers. The hospital and council affiliations are typical OpenAlex name mix-ups. The last card is the only issue that comes from RIS, and it is unconfirmed.");

  // ============================================================ 21 · Where errors come from
  s = content("Where the errors come from", "Part 4 · Auditing the knowledge graph");
  {
    const cols = [
      [fa.FaProjectDiagram, C.accent3, "Knowledge-graph build", "26 of 26", "confirmed errors",
        ["Affiliations per person, from OpenAlex", "RIS type “conference” mapped to “other”", "ISSN built from the ISBN", "Duplicate papers, editors, DOIs"]],
      [fa.FaUniversity, C.accent1, "RIS", "0 of 26", "confirmed errors",
        ["Gaps: keywords, publisher, ISSN, URL", "Names with initials only (“Weihs, C”)", "One questionable ISSN (1941-0026)"]],
    ];
    for (let i = 0; i < 2; i++) {
      const x = 0.6 + i * 6.2;
      card(s, x, 1.45, 5.9, 5.35);
      await iconCircle(s, cols[i][0], x + 0.35, 1.75, 0.75, cols[i][1]);
      text(s, cols[i][2], { x: x + 1.3, y: 1.9, w: 4.4, h: 0.5, fontSize: 20, bold: true, fontFace: THEME.headFontFace, color: C.text2 });
      text(s, cols[i][3], { x: x + 0.35, y: 2.75, w: 5.2, h: 0.9, fontSize: 44, bold: true, fontFace: THEME.headFontFace, color: cols[i][1] });
      text(s, cols[i][4], { x: x + 0.35, y: 3.6, w: 5.2, h: 0.35, fontSize: 14, color: C.accent5 });
      text(s, cols[i][5].map((t, j, a) => ({ text: t, options: { bullet: true, breakLine: j < a.length - 1 } })), { x: x + 0.35, y: 4.15, w: 5.2, h: 2.5, fontSize: 15, paraSpaceAfter: 6 });
    }
  }
  s.addNotes("Every confirmed error comes from how the knowledge graph is built, not from RIS. RIS has gaps, which ris-fill addresses, but its existing values were correct in this sample.");

  // ============================================================ 22 · Next steps
  pres.addSection({ title: "Next steps" });
  s = pres.addSlide({ masterName: "CLOSING", sectionTitle: "Next steps" });
  s.addText("Next steps", { placeholder: "title" });
  {
    const steps = [
      ["Review the 43 open values", "in the Excel file, with the downloaded PDFs; then sign off"],
      ["Run the rest of Heike's papers", "/fill-gaps --required-only, 5 at a time on the VPN, within the Pro usage limit"],
      ["Use the VPN PDFs in the KG audit too", "some audit affiliations still rest on OpenAlex only (e.g. 46413, 46415)"],
      ["Check affiliations for all 147 Trautmann KG papers", "databases and PDFs, few agents needed"],
      ["Report the build issues to DICE", "per-paper affiliations, a conference type, no ISSN from ISBN, duplicates"],
    ];
    for (let i = 0; i < steps.length; i++) {
      const y = 1.65 + i * 1.03;
      s.addText(String(i + 1), { shape: S.ellipse, x: 0.6, y, w: 0.65, h: 0.65, fill: { color: C.accent2 }, line: { color: C.accent2 }, color: C.background1,
        fontSize: 20, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: id("num") });
      text(s, [{ text: steps[i][0] + "  ", options: { bold: true, color: C.background1 } }, { text: steps[i][1], options: { color: C.background2 } }],
        { x: 1.5, y: y - 0.02, w: 11.2, h: 0.7, fontSize: 18, valign: "middle" });
    }
  }
  s.addNotes("Proposed order: human review of what is open, then scale up with the VPN PDF step. The affiliation problem is worth reporting to the DICE group, because it affects how UPB output is counted.");

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch((e) => { console.error(e); process.exit(1); });
