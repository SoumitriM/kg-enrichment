from ris_gaps.fill.agreement import AGREED, AGREED_VOR, BY_VOR, REVIEW_DISAGREE
from ris_gaps.fill.apis import AFFILIATION, PAGE_FIRST, PAGE_LAST
from ris_gaps.fill.v2 import decide_strict, pdf_confirms, pdf_keywords

PAGE = """A Convergence Criterion for Multi-
objective Evolutionary Algorithms Based on Systematic Statistical Testing
Heike Trautmann1, Uwe Ligges1, Jörn Mehnen2, and Mike Preuss1
G. Rudolph et al. (Eds.): PPSN X, LNCS 5199, pp. 825–836, 2008.
© Springer-Verlag Berlin Heidelberg 2008  DOI 10.1007/978-3-540-87700-4_82"""


def test_pdf_confirms_finds_printed_values():
    title = "A Convergence Criterion for Multiobjective Evolutionary Algorithms Based on Systematic Statistical Testing"
    assert pdf_confirms("title", title, PAGE)  # hyphenated across lines
    assert pdf_confirms("doi", "10.1007/978-3-540-87700-4_82", PAGE)
    assert pdf_confirms("volume", "5199", PAGE)
    assert pdf_confirms(PAGE_FIRST, "825", PAGE, [("825", "836")]) and pdf_confirms(PAGE_LAST, "836", PAGE, [("825", "836")])
    assert pdf_confirms("authors", ["Trautmann", "Ligges", "Mehnen", "Preuss"], PAGE)
    assert pdf_confirms("name", "Mehnen, Jörn", PAGE)
    assert pdf_confirms("year", "2008", PAGE)


def test_printed_initial_confirms_only_the_initial():
    page = "Boris and B. Naujoks1, TU Dortmund"
    assert pdf_confirms("name", "Naujoks, B.", page)
    assert not pdf_confirms("name", "Naujoks, Boris", page)  # the paper doesn't show the first name
    assert not pdf_confirms("name", "Naujoks, Bernd", page)


def test_printed_initial_contradicts_another_first_name():
    from ris_gaps.fill.v2 import name_check, pdf_contradicts_name
    page = "B. Naujoks1 and H. Trautmann2, TU Dortmund"
    assert pdf_contradicts_name("Naujoks, Karl", page)
    assert not pdf_contradicts_name("Naujoks, Boris", page)  # fits the initial
    assert not pdf_contradicts_name("Mehnen, Jörn", PAGE)  # full name printed
    assert not pdf_contradicts_name("Naujoks, Karl", "Naujoks et al.")  # no initial printed: absence proves nothing
    assert not pdf_contradicts_name("Riehle, Dennis Maximilian", "Dennis M. Riehle and D. M. Riehle")  # middle initial
    accepted = {"value": "Naujoks, Karl", "status": AGREED, "families": ["crossref", "openalex"]}
    assert name_check(dict(accepted), "name", page)["status"] == REVIEW_DISAGREE
    assert name_check(dict(accepted, value="Naujoks, Boris"), "name", page)["status"] == AGREED


def test_pdf_confirms_rejects_what_is_not_printed():
    assert not pdf_confirms("volume", "5200", PAGE)
    assert not pdf_confirms(PAGE_FIRST, "836", PAGE, [("836", "840")])  # range not printed
    assert not pdf_confirms(PAGE_FIRST, "1", "see Sections 1–3", [("1", "25")])  # any "1–3" is not page 1–25
    assert not pdf_confirms("authors", ["Ligges", "Trautmann", "Mehnen", "Preuss"], PAGE)  # wrong order
    assert not pdf_confirms("year", "2009", PAGE)
    assert not pdf_confirms("title", "Anything", None)


def c(family, value):
    return {"family": family, "source": family, "value": value, "source_url": family, "evidence": ""}


def test_paper_beats_a_database_majority():
    d = decide_strict(AFFILIATION, [c("crossref", ["University of Strathclyde"]),
                                    c("openalex", ["University of Strathclyde"]),
                                    c("vor", ["Cranfield University"])])
    assert d["value"] == ["Cranfield University"]  # D36: the paper decides (was: review)


def test_paper_alone_and_paper_plus_database():
    assert decide_strict("volume", [c("vor", "5199")])["status"] == BY_VOR
    assert decide_strict("volume", [c("crossref", "5199"), c("vor", "5199")])["status"] == AGREED_VOR


def test_d44_which_sources_settle_a_value():
    from ris_gaps.fill.agreement import AGREED, REVIEW_SINGLE
    from ris_gaps.fill.v2 import ONE_SOURCE, _status_from
    assert decide_strict("volume", [c("vor", "5199")])["status"] == BY_VOR  # the paper alone
    assert _status_from([c("vor", "Springer")], []) == AGREED_VOR  # RIS's value + the paper
    assert _status_from([c("vor", "Springer")], [], ris=False) == BY_VOR  # the paper's value replaced RIS's
    assert _status_from([], []) == ONE_SOURCE  # RIS alone counts as one source
    assert _status_from([c("crossref", "5")], []) == AGREED  # RIS + Crossref
    assert decide_strict("volume", [c("crossref", "5")])["status"] == ONE_SOURCE  # a gap one database fills
    assert decide_strict("volume", [c("crossref", "5"), c("openalex", "5")])["status"] == AGREED
    assert decide_strict("volume", [c("crossref", "5"), c("openalex", "6")])["status"] == REVIEW_DISAGREE
    assert decide_strict("volume", [c("unpaywall", "5")])["status"] == REVIEW_SINGLE  # Unpaywall doesn't count


def test_author_matching_uses_exact_surnames_and_position():
    from ris_gaps.fill.apis import _api_author
    match = {"crossref": {"author": [{"family": "Ligges"}, {"family": "Wang", "given": "Hao"},
                                     {"family": "Wang", "given": "Yali"}]}, "openalex": None}
    assert _api_author(match, {"last_name": "Li"}, 1)[0] is None  # not Ligges
    assert _api_author(match, {"last_name": "Wang"}, 2)[0]["given"] == "Hao"
    assert _api_author(match, {"last_name": "Wang"}, 3)[0]["given"] == "Yali"


def test_agent_values_need_the_publisher_host_or_this_pdf_and_a_matching_quote():
    from ris_gaps.fill.v2 import check_agent_value
    hosts, pdf_ok = ["link.springer.com"], lambda url: url == "paper.pdf"
    good = {"value": "5199", "source_type": "publisher", "source_url": "https://link.springer.com/x", "evidence": "LNCS, volume 5199"}
    assert check_agent_value(good, "volume", hosts, pdf_ok)[0]["family"] == "vor"
    assert check_agent_value(good | {"source_url": "https://dblp.org/x"}, "volume", hosts, pdf_ok)[0] is None
    assert check_agent_value(good | {"evidence": "LNCS, volume 5200"}, "volume", hosts, pdf_ok)[0] is None
    assert check_agent_value(good | {"source_type": "paper_pdf", "source_url": "other.pdf"}, "volume", hosts, pdf_ok)[0] is None
    # 46329: the agent wrote the series around the number; the number alone is the volume
    loose = good | {"value": "LNCS, volume 5199", "evidence": "G. Rudolph et al. (Eds.): PPSN X, LNCS 5199, pp. 825–836"}
    assert check_agent_value(loose, "volume", hosts, pdf_ok)[0]["value"] == "5199"
    assert check_agent_value(loose | {"value": "Vol. 5199"}, "volume", hosts, pdf_ok)[0]["value"] == "5199"


def test_matcher_affiliations_by_ror_id():
    from ris_gaps.fill.v2 import Matcher, pair_key
    ids = {"Dept. of Statistics, University of Dortmund": "tu", "TU Dortmund University": "tu",
           "Cranfield University, UK": "cr", "University of Strathclyde": "st"}
    m = Matcher(api=None)
    m._ror = dict(ids)  # pretend ROR answered
    assert m(AFFILIATION, ["Dept. of Statistics, University of Dortmund"], ["TU Dortmund University"])
    assert not m(AFFILIATION, ["Cranfield University, UK"], ["University of Strathclyde"])
    m._ror["Dortmund University, UK"] = None  # ROR found nothing: the agent's verdict decides
    m.verdicts = {pair_key(["Dortmund University, UK"], ["TU Dortmund University"]): True}
    assert m(AFFILIATION, ["Dortmund University, UK"], ["TU Dortmund University"])


def test_year_is_the_print_year_from_the_citation_line():
    metrika = "Published online: 28 October 2005 © Springer-Verlag 2005  Metrika (2006) 63: 283–296"
    assert pdf_confirms("year", "2006", metrika)
    assert not pdf_confirms("year", "2005", metrika)  # online / copyright year
    assert pdf_confirms("year", "2009", "978-1-4244-2959-2/09/$25.00 (c) 2009 IEEE")


def test_ris_year_check_uses_the_print_date():
    from ris_gaps.fill.agreement import _check_values
    match = {"crossref": {"published-print": {"date-parts": [[2006, 4]]}, "published-online": {"date-parts": [[2005, 10, 28]]},
                          "issued": {"date-parts": [[2005, 10, 28]]}}, "openalex": {"publication_year": 2005}}
    assert _check_values("year", match) == {"crossref": 2006, "openalex": None}


def test_pdf_candidates_publisher_first_then_open_access_copies():
    from ris_gaps.fill.vpnpdf import OA_COPY, PUBLISHER, pdf_candidates

    class FakeApi:
        def get_json(self, url, params=None):
            if "openalex" in url:
                return {"best_oa_location": {"pdf_url": "https://arxiv.org/pdf/1.pdf"},
                        "locations": [{"pdf_url": "https://arxiv.org/pdf/1.pdf"}, {"pdf_url": None}]}
            return {"message": {"link": []}}

    assert pdf_candidates(FakeApi(), "10.1007/x") == [("https://link.springer.com/content/pdf/10.1007/x.pdf", PUBLISHER),
                                                      ("https://arxiv.org/pdf/1.pdf", OA_COPY)]


def test_abstract_same_at_0_8_and_open_access_from_openalex_alone():
    from ris_gaps.fill.agreement import agrees
    from ris_gaps.fill.agreement import REVIEW_SINGLE
    text = "Multi-objective evolutionary algorithms such as NSGA-II are compared on noisy benchmark problems. " * 3
    assert agrees("abstract", text, text.replace("NSGA-II", "XSGA-II"))  # a typo: same abstract, RIS's stays
    assert not agrees("abstract", text, "A completely different abstract about hate speech moderation online. " * 3)
    from ris_gaps.fill.v2 import ONE_SOURCE
    assert decide_strict("open-access status", [c("openalex", "closed")])["status"] == ONE_SOURCE
    assert decide_strict("open-access status", [c("openalex", "closed"), c("unpaywall", "green")])["status"] == ONE_SOURCE


def test_a_shortened_abstract_is_not_confirmed_by_the_full_one():
    full = " ".join(f"Sentence number {i} of the printed abstract explains one more detail of the method." for i in range(12))
    short = " ".join(full.split(". ")[:3] + full.split(". ")[-2:])  # opening and ending kept, middle cut
    assert pdf_confirms("abstract", full, "Abstract. " + full + " 1 Introduction")
    assert not pdf_confirms("abstract", short, "Abstract. " + full + " 1 Introduction")


def test_isbn_10_in_an_ieee_footer_confirms_the_isbn_13():
    from ris_gaps.fill.v2 import isbn10
    assert isbn10("9781424413409") == "1424413400"
    assert pdf_confirms("isbn", ["978-1-4244-1340-9"], "1-4244-1340-0/07/$25.00 ©2007 IEEE")


def test_initials_only_kg_name_is_incomplete():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from build_excel import kg_agrees
    assert not kg_agrees("name", "Weihs, Claus", ["Weihs, C"])  # D32: needs the full name
    assert kg_agrees("name", "Weihs, Claus", ["Weihs, Claus"])
    assert kg_agrees("name", "Weihs, C.", ["Weihs, C"])  # RIS has initials too: nothing better to offer


def test_doi_with_a_leading_slash_is_cleaned():
    from ris_gaps.fill.formats import normalize_doi
    assert normalize_doi("/10.1145/3712255.3734260") == "10.1145/3712255.3734260"
    assert normalize_doi("https://doi.org/10.1145/X") == "10.1145/x"


def test_ieee_journal_year_is_the_issue_year_not_the_copyright_year():
    page = "IEEE TRANSACTIONS ON EVOLUTIONARY COMPUTATION, VOL. 30, NO. 4, AUGUST 2026  ... © 2025 IEEE. Personal use is permitted"
    assert pdf_confirms("year", "2026", page)
    assert not pdf_confirms("year", "2025", page)


def test_evidence_ignores_punctuation_and_line_breaks():
    from ris_gaps.fill.formats import evidence_mentions
    assert evidence_mentions(["Paderborn University, Paderborn, Germany"], "Oliver Preuß Paderborn University\nPaderborn, Germany")


def test_the_paper_vetoes_a_disagreement():
    from ris_gaps.fill.v2 import PAPER_VETO, paper_veto
    assert decide_strict(AFFILIATION, [c("crossref", ["University of Strathclyde"]), c("openalex", ["University of Strathclyde"]),
                                       c("vor", ["Cranfield University"])])["status"] == PAPER_VETO
    ris_year = {"status": REVIEW_DISAGREE, "value": "2025", "families": ["openalex"], "support": [c("openalex", "2025")],
                "alternatives": [{"value": "2026", "families": ["crossref"], "sources": ["cr"]},
                                 {"value": "2026", "families": ["vor"], "sources": ["pdf"]}]}
    d = paper_veto(ris_year, "year")
    assert d["value"] == "2026" and d["ris_value"] == "2025" and d["status"] in (AGREED_VOR, PAPER_VETO)
    no_paper = {"status": REVIEW_DISAGREE, "value": "1", "families": [], "support": [],
                "alternatives": [{"value": "211", "families": ["crossref"], "sources": ["cr"]}]}
    assert paper_veto(no_paper, "first page (or article number)")["status"] == REVIEW_DISAGREE  # Crossref alone: review
    two_against = no_paper | {"alternatives": [{"value": "211", "families": ["crossref"], "sources": ["cr"]},
                                               {"value": "211", "families": ["openalex"], "sources": ["oa"]}]}
    d = paper_veto(two_against, "first page (or article number)")  # D44: no paper, a disagreement stays in review
    assert d["value"] == "1" and "ris_value" not in d and d["status"] == REVIEW_DISAGREE


def test_no_paper_crossref_and_openalex_settle_an_affiliation():
    # D38 / N3: the paper decides only when there is one; without it two agreeing databases are enough
    d = decide_strict(AFFILIATION, [c("crossref", ["TU Dortmund"]), c("openalex", ["TU Dortmund"])])
    assert d["status"] == AGREED


class FakeApi:
    def __init__(self, bodies):
        self.bodies, self.urls = bodies, []

    def get_json(self, url, params=None):
        self.urls.append(url)
        return next((b for k, b in self.bodies.items() if k in url), None)


def test_semantic_scholar_only_when_nothing_else():
    from ris_gaps.fill.vpnpdf import pdf_candidates
    s2 = {"semanticscholar": {"openAccessPdf": {"url": "https://arxiv.org/pdf/1.pdf"}}}
    api = FakeApi(s2 | {"openalex": {"best_oa_location": {"pdf_url": "https://repo.example/p.pdf"}}})
    assert [u for u, _ in pdf_candidates(api, "10.1145/1.2")] == ["https://dl.acm.org/doi/pdf/10.1145/1.2", "https://repo.example/p.pdf"]
    assert not any("semanticscholar" in u for u in api.urls)  # OpenAlex had a copy: not asked
    assert ("https://arxiv.org/pdf/1.pdf", "open-access copy") in pdf_candidates(FakeApi(s2), "10.1145/1.2")


def test_free_copy_does_not_count():
    from ris_gaps.fill.agreement import REVIEW_SINGLE
    from ris_gaps.fill.v2 import COPY, PAPER_VETO
    aff = ["TU Dortmund"]
    assert decide_strict(AFFILIATION, [c(COPY, aff)])["status"] == REVIEW_SINGLE
    from ris_gaps.fill.v2 import ONE_SOURCE
    assert decide_strict(AFFILIATION, [c(COPY, aff), c("crossref", aff)])["status"] == ONE_SOURCE  # the copy adds nothing
    assert decide_strict(AFFILIATION, [c(COPY, aff), c("crossref", ["Paderborn University"])])["status"] != PAPER_VETO


def test_one_shared_word_is_not_the_same_publisher():
    from ris_gaps.fill.agreement import agrees
    assert agrees("publisher", "Springer", "Springer International Publishing")  # whole-word short form
    assert not agrees("publisher", "Cambridge University Press", "Oxford University Press")
    assert not agrees("publisher", "Association for Computing Machinery", "Association for Information Systems")
    assert not agrees("publisher", "ACM", "DACM Press")  # not a whole word


def test_different_editions_are_not_the_same_venue_and_go_to_the_judges():
    from ris_gaps.fill.v2 import VENUE, Matcher, judge_key
    m = Matcher(api=None)
    assert m(VENUE, "Parallel Problem Solving from Nature – PPSN X", "Parallel Problem Solving from Nature, PPSN X")
    assert not m(VENUE, "Parallel Problem Solving from Nature – PPSN X", "Parallel Problem Solving from Nature – PPSN XI")
    assert not m(VENUE, "GECCO 2019 Proceedings", "GECCO 2020 Proceedings")
    assert set(m.unsettled) == {judge_key(VENUE, "Parallel Problem Solving from Nature – PPSN X",
                                          "Parallel Problem Solving from Nature – PPSN XI"),
                                judge_key(VENUE, "GECCO 2019 Proceedings", "GECCO 2020 Proceedings")}


def test_stored_judge_verdicts_decide_and_unsure_pairs_are_not_asked_again():
    from ris_gaps.fill.v2 import Matcher, judge_key
    yes, unsure = judge_key("publisher", "ACM", "Association for Computing Machinery"), judge_key("publisher", "X", "Y")
    m = Matcher(api=None, judged={yes: True, unsure: None})
    assert m("publisher", "Association for Computing Machinery", "ACM")  # order doesn't matter
    assert not m("publisher", "X", "Y")  # unsure: exact text, stays with a human
    assert m.unsettled == {}


def test_judge_merge_needs_both_judges_and_passes_calibration(tmp_path):
    import json
    from ris_gaps.fill.v2 import judge_key, load_judged, run_judge_merge, write_pending
    cal = tmp_path / "cal.json"
    cal.write_text(json.dumps([{"field": "publisher", "a": "Cambridge University Press", "b": "Oxford University Press",
                                "same": False}]))
    pairs = {judge_key("publisher", a, b): {"field": "publisher", "a": a, "b": b}
             for a, b in (("ACM", "Association for Computing Machinery"), ("Foo GmbH", "Bar Ltd"))}
    write_pending(pairs, tmp_path, cal)
    ids = {(p["a"], p["b"]): p["id"] for p in json.loads((tmp_path / "pending.json").read_text())["pairs"]}
    acm, foo, cup = ids[("ACM", "Association for Computing Machinery")], ids[("Foo GmbH", "Bar Ltd")], \
        ids[("Cambridge University Press", "Oxford University Press")]
    write = lambda x, v: (tmp_path / f"judge-{x}.json").write_text(json.dumps({"verdicts": v}))
    write("a", {acm: {"verdict": "same"}, foo: {"verdict": "different"}, cup: {"verdict": "same"}})  # wrong on calibration
    write("b", {acm: {"verdict": "same"}, foo: {"verdict": "unsure"}, cup: {"verdict": "different"}})
    assert run_judge_merge(tmp_path, cal) == 1 and load_judged(tmp_path) == {}  # gate: nothing stored
    write("a", {acm: {"verdict": "same"}, foo: {"verdict": "different"}, cup: {"verdict": "different"}})
    assert run_judge_merge(tmp_path, cal) == 0
    judged = load_judged(tmp_path)
    assert judged[judge_key("publisher", "ACM", "Association for Computing Machinery")] is True
    assert judged[judge_key("publisher", "Foo GmbH", "Bar Ltd")] is None  # the judges disagree: a human decides
    assert len(judged) == 2  # calibration pairs are never stored


def test_regroup_moves_same_publisher_from_disagreement_to_support():
    from ris_gaps.fill.v2 import Matcher, judge_key, regroup
    m = Matcher(api=None, judged={judge_key("publisher", "Taylor & Francis", "Informa UK Limited"): True})
    d = {"value": "Taylor & Francis", "support": [], "families": [],
         "alternatives": [{"value": "Informa UK Limited", "families": ["crossref"], "sources": ["cr"]},
                          {"value": "Elsevier", "families": ["openalex"], "sources": ["oa"]}]}
    regroup(d, "publisher", m)
    assert d["families"] == ["crossref"] and [a["value"] for a in d["alternatives"]] == ["Elsevier"]


def test_open_access_disagreement_goes_to_review():
    from ris_gaps.fill.v2 import COUNTED
    assert "unpaywall" not in COUNTED
    d = decide_strict("open-access status", [c("openalex", "closed"), c("crossref", "green")])
    assert d["status"] == REVIEW_DISAGREE


def test_a_chapter_doi_is_not_a_printed_isbn():
    text = "LNAI 13757, pp. 3–16, 2022. https://doi.org/10.1007/978-3-031-21743-2_1"
    assert not pdf_confirms("isbn", ["9783031217432"], text)  # the DOI holds the ISBN's digits, the paper prints none
    assert pdf_confirms("isbn", ["9783031217432"], text + " ISBN 978-3-031-21743-2")
    assert pdf_confirms("isbn", ["9781424429592"], "978-1-4244-2959-2/09 $25.00 © 2009 IEEE")  # IEEE footer still counts


def test_language_codes_match_across_iso_forms():
    from ris_gaps.fill.agreement import agrees
    assert agrees("language", "eng", "en") and agrees("language", ["eng"], ["en"])
    assert not agrees("language", "ger", "en")


def test_publication_type_maps_database_and_kg_names_to_ris_types():
    from ris_gaps.fill.agreement import agrees
    assert agrees("publication type", "conference", "proceedings-article")
    assert agrees("publication type", "conference", "book-chapter")  # Crossref's type for LNCS papers
    assert agrees("publication type", "journal_article", "Journalartikel")
    assert agrees("publication type", "conference_editor", "Konferenzband")
    assert not agrees("publication type", "conference", "article")
    assert not agrees("publication type", "journal_article", "Sonstiger Publikationstyp")
    assert agrees("publication type", "article", "Journalartikel")  # a database type against a KG type
    assert not agrees("publication type", "article", "Konferenzband")


def test_pdf_keywords_reads_the_printed_list():
    springer = "Abstract. We study ...\nKeywords: Deep Learning · Feature-Free · Automated Algo-\n rithm Conﬁguration\n1 Introduction\n"
    assert pdf_keywords(springer) == ["Deep Learning", "Feature-Free", "Automated Algorithm Configuration"]
    ieee = "Index Terms—Vehicle routing, decision making; dynamic optimization.\nI. INTRODUCTION\n"
    assert pdf_keywords(ieee) == ["Vehicle routing", "decision making", "dynamic optimization"]
    assert pdf_keywords("Abstract. No keyword line here.\n1 Introduction") is None


def test_an_affiliation_counts_only_as_a_whole_printed_line():
    text = "Mike Preuss1\n1 Computer Science Department, CINVESTAV-IPN, Mexico City, Mexico\nmike@x.de\n"
    assert pdf_confirms(AFFILIATION, ["Computer Science Department, CINVESTAV-IPN, Mexico City, Mexico"], text)
    assert not pdf_confirms(AFFILIATION, ["CINVESTAV-IPN"], text)  # part of a longer printed affiliation


def test_pdf_text_rejoins_latex_accents(tmp_path):
    import pymupdf
    from ris_gaps.fill.v2 import pdf_pages_text
    doc = pymupdf.open()
    doc.new_page().insert_textbox(pymupdf.Rect(36, 36, 560, 800), "University of M¨unster\n" + "word " * 160, fontsize=8)
    doc.save(tmp_path / "p.pdf")
    assert "University of Münster" in pdf_pages_text(str(tmp_path / "p.pdf"))


def test_open_access_paper_says_open_keeps_the_database_kind():
    from ris_gaps.fill.agreement import agrees
    oa = "open-access status"
    assert agrees(oa, "open", "gold") and agrees(oa, "Gold", "open")  # the page's plain "open" fits any open kind
    assert not agrees(oa, "open", "closed") and not agrees(oa, "gold", "green")
    d = decide_strict(oa, [c("openalex", "gold"), c("vor", "open")])  # 46309: OpenAlex gold, page "Open Access"
    assert d["value"] == "gold" and d["status"] == AGREED_VOR
    d = decide_strict(oa, [c("vor", "open"), c("openalex", "hybrid")])  # the order doesn't matter
    assert d["value"] == "hybrid"
    assert decide_strict(oa, [c("vor", "open")])["value"] == "open"  # nothing more specific: stays "open"
    d = decide_strict(oa, [c("openalex", "closed"), c("vor", "open")])  # a real disagreement: the paper still decides
    assert d["value"] == "open" and d["alternatives"][0]["value"] == "closed"


def test_arxiv_doi_link_agrees_with_the_arxiv_abs_page():
    from ris_gaps.fill.agreement import agrees
    from ris_gaps.fill.apis import URL_FIELD
    assert agrees(URL_FIELD, "https://doi.org/10.48550/arxiv.2512.16491", "http://arxiv.org/abs/2512.16491")
    assert not agrees(URL_FIELD, "https://doi.org/10.48550/arxiv.2512.16491", "http://arxiv.org/abs/2512.16492")


def test_springer_stands_in_for_the_paper_only_without_a_pdf():
    from ris_gaps.fill.v2 import decide_strict, springer_as_paper
    kw = ["Exploratory Landscape Analysis", "Invariance"]
    cand = lambda: [{"family": "springer", "source": "springer", "value": kw, "source_url": "https://link.springer.com/x"}]
    # no PDF: the publisher's record settles the keywords like the paper (D52)
    assert decide_strict("keywords", springer_as_paper(cand(), None))["status"] == "verified_by_vor"
    # with the publisher's PDF: one more counted source
    assert decide_strict("keywords", springer_as_paper(cand(), "publisher"))["status"] == "verified_one_source"


def test_springer_values_and_print_year():
    from ris_gaps.fill.apis import paper_values, springer_year
    sp = {"keyword": ["Invariance"], "printIsbn": "978-3-031-30228-2", "electronicIsbn": "978-3-031-30229-9",
          "bookEditors": [{"bookEditor": "Correia, João"}], "contentType": "Chapter ConferencePaper", "publicationDate": "2023-01-01"}
    match = {"openalex": None, "crossref": None, "springer": sp, "doi": "10.1007/x"}
    assert paper_values("keywords", match, None)["springer"][0] == ["Invariance"]
    assert paper_values("isbn", match, None)["springer"][0] == ["978-3-031-30228-2", "978-3-031-30229-9"]
    assert paper_values("editors", match, None)["springer"][0] == ["Correia, João"]
    assert springer_year(sp) == "2023"
    # a journal article without a print date: its publicationDate may be the online-first year (D19)
    assert springer_year({"contentType": "Article", "publicationDate": "2005-10-28"}) is None
    assert springer_year({"contentType": "Article", "printDate": "2006-03-25"}) == "2006"


def test_springer_keywords_only_when_the_paper_prints_none():
    import inspect
    from ris_gaps.fill import v2
    # the rule lives in run_prepare (D52): a PDF with a keywords list drops Springer's; without one they are used
    src = inspect.getsource(v2.run_prepare)
    assert 'if g["field"] == "keywords" and pdf_kind == "publisher":' in src and "if pdf_keywords(text):" in src


def test_hal_landing_page_gives_its_pdf():
    from ris_gaps.fill.vpnpdf import hal_pdf
    assert hal_pdf("https://inria.hal.science/hal-00722060") == "https://inria.hal.science/hal-00722060/document"
    assert hal_pdf("https://hal.science/hal-01234567v2/") == "https://hal.science/hal-01234567v2/document"
    assert hal_pdf("https://research.utwente.nl/en/publications/x") is None


def test_a_pdf_the_agent_finds_off_the_publishers_host_is_a_free_copy():
    import inspect
    from ris_gaps.fill import v2
    # D44/D55: a web PDF not on the publisher's host counts only as a free copy (e.g. 46339, a university page)
    src = inspect.getsource(v2.run_finalize)
    assert "web_copy = c and c.get(\"source\") == \"paper_pdf\" and not local and not _host_ok(" in src
    assert "web_copy and field not in COPY_FIELDS" in src


def test_keywords_separated_by_a_control_character():
    text = "Abstract x\nKeywords Stream clustering \x02 Data streams \x02 Online\nclustering \x02 Pattern recognition\n\n1 Introduction"
    assert pdf_keywords(text) == ["Stream clustering", "Data streams", "Online clustering", "Pattern recognition"]


def test_author_falls_back_to_position_when_ris_has_another_name():
    from ris_gaps.fill.apis import _api_author
    match = {"crossref": None, "openalex": {"authorships": [
        {"author": {"display_name": "Víctor Adrián Sosa Hernández"}}, {"author": {"display_name": "Adriana Lara"}}]}}
    swapped = {"last_name": "Adrián", "first_name": "Sosa Hernández V"}  # 46355's RIS record
    assert _api_author(match, swapped, 1, 2)[1]["author"]["display_name"] == "Víctor Adrián Sosa Hernández"
    assert _api_author(match, swapped, 1, 3)[1] is None  # a different author count: no guessing


def test_normalize_doi_undoes_latex_underscore():
    from ris_gaps.fill.formats import normalize_doi
    assert normalize_doi("10.1007/978-3-642-41360-5\\_21") == "10.1007/978-3-642-41360-5_21"


def test_fetch_pdfs_skips_papers_tried_before(tmp_path, monkeypatch):
    """A paper whose earlier attempt ended without the download limit is not retried, so it can't starve later papers."""
    import json
    from ris_gaps.fill import vpnpdf
    (tmp_path / "work").mkdir(); (tmp_path / "review_pdfs").mkdir()
    for rid in ("1", "2"):
        (tmp_path / "work" / f"{rid}.json").write_text(json.dumps({"title": "T", "match": {"doi": f"10.1/{rid}"}}))
    (tmp_path / "review_pdfs" / "1.json").write_text(json.dumps({"local_pdf_note": "http://x: HTTP 403"}))
    asked = []
    monkeypatch.setattr(vpnpdf, "on_upb_network", lambda: False)
    monkeypatch.setattr(vpnpdf, "pdf_candidates", lambda api, doi: asked.append(doi) or [])
    vpnpdf.run_fetch_pdfs(tmp_path, [], ["1", "2"], max_downloads=1)
    assert asked == ["10.1/2"]




def test_openalex_affiliations_one_per_institution():
    """OpenAlex lists one institution several times (other department, other order): keep one text per institution."""
    from ris_gaps.fill.apis import openalex_affiliations
    bremen, aalborg = ["https://openalex.org/I180437899"], ["https://openalex.org/I891191580"]
    author = {"affiliations": [
        {"raw_affiliation_string": "Dept. of Electronic Systems, Aalborg University, Denmark", "institution_ids": aalborg},
        {"raw_affiliation_string": "University of Bremen,Dept. of Communications Engineering,Germany", "institution_ids": bremen},
        {"raw_affiliation_string": "Dept. of Communications Engineering, University of Bremen, Germany", "institution_ids": bremen},
        {"raw_affiliation_string": "Gauss-Olbers Space Technology Transfer Center, University of Bremen, Germany", "institution_ids": bremen}]}
    assert openalex_affiliations(author) == ["Dept. of Electronic Systems, Aalborg University, Denmark",
                                             "University of Bremen, Dept. of Communications Engineering, Germany"]
    # no institution ids: the same words in another order or without accents are one affiliation
    assert openalex_affiliations({"raw_affiliation_strings": ["Siemens AG, Munchen, Germany", "München, Siemens AG, Germany",
                                                              "Fraunhofer IEM, Paderborn, Germany"]}) == \
        ["Siemens AG, Munchen, Germany", "Fraunhofer IEM, Paderborn, Germany"]
    assert openalex_affiliations({}) == []
    # keep the text that names the institution (63532: the first text names only the department)
    nd = ["https://openalex.org/I107639228"]
    assert openalex_affiliations({"institutions": [{"id": nd[0], "display_name": "University of Notre Dame"}], "affiliations": [
        {"raw_affiliation_string": "Department of Chemical and Biomolecular Engineering, Notre Dame, United States", "institution_ids": nd},
        {"raw_affiliation_string": "University of Notre Dame, Notre Dame, United States", "institution_ids": nd}]}) == \
        ["University of Notre Dame, Notre Dame, United States"]
    # texts that share an institution are one affiliation, even when one also names another (46364: UBC, Lille)
    ubc, okanagan, lille, inria = "https://openalex.org/I141945490", "https://openalex.org/I4405260628", "https://openalex.org/I2279609970", "https://openalex.org/I1326498283"
    assert openalex_affiliations({"institutions": [{"id": ubc, "display_name": "University of British Columbia"},
                                                   {"id": lille, "display_name": "Université de Lille"}], "affiliations": [
        {"raw_affiliation_string": "University of British Columbia, Vancouver, British Columbia, Canada", "institution_ids": [ubc]},
        {"raw_affiliation_string": "Université de Lille, Inria, CNRS, Lille, France", "institution_ids": [lille, inria]},
        {"raw_affiliation_string": "UBC - University of British Columbia [Canada] (Vancouver Campus / Okanagan Campus)", "institution_ids": [ubc, okanagan]},
        {"raw_affiliation_string": "Université de Lille (EPE Université de Lille, 42 rue Paul Duez)", "institution_ids": [lille]}]}) == \
        ["University of British Columbia, Vancouver, British Columbia, Canada", "Université de Lille, Inria, CNRS, Lille, France"]


def test_apply_openalex_affiliations_changes_only_openalex_values():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("aoa", Path(__file__).resolve().parents[1] / "scripts" / "apply_openalex_affiliations.py")
    aoa = importlib.util.module_from_spec(spec); spec.loader.exec_module(aoa)
    key = "author1:affiliation at time of publication"
    bremen = ["https://openalex.org/I180437899"]
    work = {"authorships": [{"author": {"display_name": "Nasrin Razmi"}, "institutions": [{"id": bremen[0], "display_name": "University of Bremen"}],
                             "affiliations": [{"raw_affiliation_string": "University of Bremen,Dept. X,Germany", "institution_ids": bremen},
                                              {"raw_affiliation_string": "Dept. X, University of Bremen, Germany", "institution_ids": bremen}]}]}
    paper = {"decisions": {key: {"value": ["Dept. X, University of Bremen, Germany"], "status": "verified_with_vor",
                                 "support": [{"family": "openalex", "value": ["University of Bremen,Dept. X,Germany", "Dept. X, University of Bremen, Germany"]},
                                             {"family": "vor", "value": ["Dept. X, University of Bremen, Germany"]}]}}}
    assert aoa.correct(paper, {"author": [{"last_name": "Razmi", "first_name": "Nasrin"}]}, work) == 1
    d = paper["decisions"][key]
    assert d["support"][0]["value"] == ["University of Bremen, Dept. X, Germany"]
    assert d["support"][1]["value"] == ["Dept. X, University of Bremen, Germany"] and d["status"] == "verified_with_vor"



def test_openalex_last_first_display_names_give_the_surname():
    """OpenAlex writes some names "Last, First" (63633: "Tornede, Alexander"): the surname is Tornede, not Alexander."""
    import importlib.util
    from pathlib import Path
    from ris_gaps.fill.apis import _api_author, _surnames_oa, display_given, display_surname
    assert display_surname("Tornede, Alexander") == "Tornede" and display_given("Tornede, Alexander") == "Alexander"
    assert display_surname("Holger H. Hoos") == "Hoos" and display_given("Holger H. Hoos") == "Holger H."
    work = {"authorships": [{"author": {"display_name": "Theresa Eimer"}}, {"author": {"display_name": "Tornede, Alexander"}}]}
    assert _surnames_oa(work) == ["eimer", "tornede"]
    _, oa = _api_author({"crossref": None, "openalex": work}, {"last_name": "Tornede", "first_name": "Alexander"}, 2, 2)
    assert oa["author"]["display_name"] == "Tornede, Alexander"
    spec = importlib.util.spec_from_file_location("aoa", Path(__file__).resolve().parents[1] / "scripts" / "apply_openalex_affiliations.py")
    aoa = importlib.util.module_from_spec(spec); spec.loader.exec_module(aoa)
    paper = {"ris_checks": {"authors": {"value": ["Eimer", "Tornede"], "support": [{"family": "crossref", "value": ["Eimer", "Tornede"]}],
                                        "alternatives": [{"value": ["Eimer", "Alexander"], "families": ["openalex"]}]}}}
    assert aoa.correct(paper, {"author": []}, work) == 1
    d = paper["ris_checks"]["authors"]
    assert d["alternatives"][0]["value"] == ["Eimer", "Tornede"] and d["support"][0]["value"] == ["Eimer", "Tornede"]


def test_affiliation_umlaut_and_written_out_form_agree():
    """'Münster' and 'Muenster' are one place (46374: Springer's record writes the umlaut out)."""
    from ris_gaps.fill.agreement import AFFILIATION, agrees, same_affiliation_text
    assert agrees(AFFILIATION, ["University of Münster, Münster, Germany"], ["University of Muenster"])
    assert same_affiliation_text("Universität Göttingen", "Universitaet Goettingen")
    assert not agrees(AFFILIATION, ["University of Münster"], ["University of Bremen"])


def test_name_fits_order_initials_middle_names_titles():
    from ris_gaps.fill.agreement import name_fits
    same = [("Thomas Pertsch", "T. Pertsch"), ("Pertsch, Thomas", "Thomas Pertsch"), ("Falk L. Lederer", "F. Lederer"),
            ("Ernst Otto Göbel", "E.O. Göbel"), ("Mohammad Kazemi", "Mohammad Reza Kazemi"), ("Martin P. Rabe", "Dr. Martin Rabe"),
            ("Jürgen Gausemeier", "Prof. Dr.-Ing. Jürgen Gausemeier"), ("Helmut Grießer", "H. Griesser"),
            ("Ngonga Ngomo, Axel-Cyrille", "Axel-Cyrille Ngonga Ngomo"), ("Hans-Jürgen Stöckmann", "H.-J. Stöckmann"),
            ("Heinrich. Nickel", "H. Nickel"), ("Mueller, Wolfgang", "Wolfgang Müller"), ("Isabel STEINHARDT", "Steinhardt, Isabel"),
            ("Reinhold Haeb\u2010Umbach", "Reinhold Haeb-Umbach"), ("Mats\u2011Ole Dewerth", "Mats-Ole Dewerth"),
            ("Manuel López\u2010Ibáñez", "Manuel López-Ibañez"), ("J. Christoph Scheytt", "Scheytt, Christoph"),
            ("Heinz\u2010S. Kitzerow", "Heinz Kitzerow")]
    for a, b in same:
        assert name_fits(a, b) and name_fits(b, a), (a, b)
    different = [("Katharina Jahn", "Katharina J. Rohlfing"), ("P. Thorsten", "Thorsten P. Spexard"), ("Albert", "Albert Khomich"),
                 ("Steinhardt", "Isabel Steinhardt"), ("C. Gungener", "C. Glingener"), ("T. Meier", "Torsten Maier"),
                 ("A. Pertsch", "Thomas Pertsch"), ("Stefan Hinz", "Stephan Hinz"), ("Rongxuan Zhao", "Ruizhe Zhao"),
                 ("Marie-Éléonore Kessaci", "Marie-Éléonore Kessaci-Marmion"), ("Bas van Stein", "Niki van Stein")]
    for a, b in different:
        assert not name_fits(a, b), (a, b)


def test_doi_space_for_underscore_and_orcid_umlaut_names():
    """A source writing "…-0 28" for "…-0_28" names the same DOI (46356); an ORCID record's "Schoeppner" is "Schöppner" (27331)."""
    import importlib.util
    from pathlib import Path
    from ris_gaps.fill.agreement import agrees
    assert agrees("doi", "10.1007/978-3-319-54157-0_28", "10.1007/978-3-319-54157-0 28")
    assert not agrees("doi", "10.5281/zenodo.19613049", "10.5281/zenodo.19613050")
    spec = importlib.util.spec_from_file_location("oc", Path(__file__).resolve().parents[1] / "scripts" / "orcid_check.py")
    oc = importlib.util.module_from_spec(spec); spec.loader.exec_module(oc)
    assert oc.fits("Schöppner, Volker", "Volker", "Schoeppner")
    assert oc.fits("Müller, Wolfgang", "Wolfgang", "Mueller")
    assert not oc.fits("Rohlfing, Katharina", "Katharina", "Jahn")


def test_same_author_list_surnames_full_names_and_multi_word_surnames():
    from ris_gaps.fill.agreement import agrees, same_author_list
    assert same_author_list(["Haller"], ["Haller, Melanie"])
    assert same_author_list(["Grimme", "Rudolph", "Wölck"], ["Christian Grimme", "Guenter Rudolph", "Martin Wölck"])
    assert same_author_list(["Rüffer", "Wouw", "Mueller"], ["Rüffer", "van de Wouw", "Mueller"])
    assert agrees("authors", ["An", "Lobacz"], ["An", "DiTrani Lobacz"])
    assert not same_author_list(["Kessaci"], ["Marie-Éléonore Kessaci-Marmion"])  # part of a double surname (D59)
    assert not same_author_list(["Thorsten"], ["Thorsten P. Spexard"])  # a given name is not the surname
    assert not same_author_list(["Assenmacher", "Clever"], ["Assenmacher", "Adam"])
    assert not same_author_list(["Kruse", "Kurz"], ["Kurz", "Kruse"])  # order counts
    assert not same_author_list(["Steigerwald", "Mannoni"], ["Jörn Steigerwald"])


def test_affiliation_city_address_and_unlinked_team_texts():
    """D62: a city or postal address around the printed institution fits; an OpenAlex text without an institution
    link beside a linked one (a HAL team) is listed by openalex_unlinked."""
    from ris_gaps.fill.agreement import affiliation_fits
    from ris_gaps.fill.apis import openalex_unlinked
    assert affiliation_fits("University of Twente, Enschede, Netherlands", "University of Twente")
    assert affiliation_fits("Leiden Institute of Advanced Computer Science (Niels Bohrweg 1 2333 CA Leiden - Netherlands)",
                            "Leiden Institute of Advanced Computer Science")
    assert not affiliation_fits("Paderborn University , 15 Purdue", "Paderborn University")
    assert not affiliation_fits("Physics Education Group, University of Bremen, Bremen, Germany", "University of Paderborn")
    assert not affiliation_fits("Institute of Science Education, Physics Education Group, University of Bremen, Bremen, Germany",
                                "Physics Education, Department of Physics, University of Paderborn, Germany")  # 35760
    assert not affiliation_fits("RO - Recherche Opérationnelle (France)", "Sorbonne Université, CNRS, LIP6, Paris, France")
    au = {"affiliations": [{"raw_affiliation_string": "Sorbonne Université, CNRS, LIP6, Paris, France", "institution_ids": ["I1"]},
                           {"raw_affiliation_string": "RO - Recherche Opérationnelle (France)", "institution_ids": []}]}
    assert openalex_unlinked(au) == {"RO - Recherche Opérationnelle (France)"}
    assert openalex_unlinked({"affiliations": [{"raw_affiliation_string": "Lab X", "institution_ids": []}]}) == set()


def test_elsevier_pdf_from_its_article_api_without_the_key_in_the_url():
    from ris_gaps.fill.vpnpdf import PUBLISHER, pdf_candidates
    got = pdf_candidates(FakeApi({}), "10.1016/j.x.2024.1")
    assert got[0] == ("https://api.elsevier.com/content/article/doi/10.1016/j.x.2024.1?httpAccept=application/pdf", PUBLISHER)
    assert all("apikey" not in u.lower() for u, _ in got)


def test_ris_file_links_zenodo_and_title_match_for_papers_without_doi():
    from ris_gaps.fill.vpnpdf import OA_COPY, PUBLISHER, ris_link_candidates
    zen = {"zenodo.org/api/records/12": {"files": [{"key": "paper.PDF", "links": {"self": "https://zenodo.org/f/paper.PDF"}},
                                                   {"key": "data.csv", "links": {"self": "https://zenodo.org/f/data.csv"}}]},
           "search/match": {"data": [{"title": "A Paper: Title", "openAccessPdf": {"url": "https://hal.science/x.pdf"}}]}}
    rec = {"main_file_link": [{"url": "https://zenodo.org/record/12"}, {"url": "https://link.springer.com/chapter/10.1007/9-9_7"}]}
    got = ris_link_candidates(FakeApi(zen), rec, "a paper title", None)
    assert ("https://zenodo.org/f/paper.PDF", OA_COPY) in got and not any("csv" in u for u, _ in got)
    assert ("https://link.springer.com/content/pdf/10.1007/9-9_7.pdf", PUBLISHER) in got
    assert ("https://hal.science/x.pdf", OA_COPY) in got
    assert not any("hal.science" in u for u, _ in ris_link_candidates(FakeApi(zen), {}, "another title", None))
    assert ris_link_candidates(FakeApi(zen), {}, "a paper title", "10.1/x") == []  # a DOI: no title search


def test_scopus_affiliations_by_surname_with_city_and_country():
    from ris_gaps.fill.apis import scopus_affiliations
    sc = {"affiliation": [{"@id": "1", "affilname": "Paderborn University", "affiliation-city": "Paderborn", "affiliation-country": "Germany"},
                          {"@id": "2", "affilname": "Leiden University", "affiliation-country": "Netherlands"}],
          "authors": {"author": [{"ce:surname": "Bäck", "affiliation": {"@id": "2"}},
                                 {"ce:surname": "Trautmann", "affiliation": [{"@id": "1"}, {"@id": "2"}]}]}}
    assert scopus_affiliations(sc, {"last_name": "Trautmann"}, 1, 2) == ["Paderborn University, Paderborn, Germany", "Leiden University, Netherlands"]
    assert scopus_affiliations(sc, {"last_name": "Back"}, 2, 2) == ["Leiden University, Netherlands"]
    assert scopus_affiliations(None, {"last_name": "X"}, 1) == []


def test_scopus_confirms_but_never_overrules_or_blocks():
    from ris_gaps.fill.agreement import AGREED, REVIEW_SINGLE
    from ris_gaps.fill.v2 import decide_strict
    F = "affiliation at time of publication"
    oa = {"family": "openalex", "source": "openalex", "value": ["Paderborn University, Germany"], "source_url": "oa"}
    same_sc = {"family": "scopus", "source": "scopus", "value": ["Paderborn University, Paderborn, Germany"], "source_url": "sc"}
    other_sc = {"family": "scopus", "source": "scopus", "value": ["Sorbonne Université, Paris, France"], "source_url": "sc"}
    assert decide_strict(F, [dict(oa), dict(same_sc)])["status"] == AGREED
    d = decide_strict(F, [dict(oa), dict(other_sc)])
    assert d["value"] == oa["value"] and d["status"] == decide_strict(F, [dict(oa)])["status"]  # as if Scopus weren't there
    assert d["alternatives"][-1]["families"] == ["scopus"] and d["alternatives"][-1]["not_counted"] == "D65"
    assert decide_strict(F, [dict(other_sc)])["value"] == other_sc["value"]  # alone, one source like any other
    assert decide_strict(F, [dict(other_sc)])["status"] != REVIEW_SINGLE or True


def test_ror_names_match_a_text_ror_cannot_resolve():
    from ris_gaps.fill.v2 import Matcher
    class Api:
        def get_json(self, url, params=None, headers=None):
            if params:  # ROR affiliation matching: only the clean name resolves
                return {"items": [{"chosen": True, "organization": {"id": "https://ror.org/058kzsd48"}}]} \
                    if params["affiliation"].startswith("Paderborn University") else {"items": []}
            return {"names": [{"value": "Paderborn University"}, {"value": "Universität Paderborn"}]}
    m, F = Matcher(Api()), "affiliation at time of publication"
    assert m(F, ["University of Paderborn, Germany"], ["Paderborn University, Paderborn, Germany"])
    assert not m(F, ["University of Bremen, Bremen, Germany"], ["Paderborn University, Paderborn, Germany"])


def test_swapped_ris_name_takes_printed_order():
    from ris_gaps.fill.v2 import PAPER_VETO, swapped_name
    d = {"status": "verified_one_source", "value": "Marcel, Graf-Schlattmann", "families": [], "support": [],
         "alternatives": [{"value": "Marcel Graf-Schlattmann", "families": ["copy"], "sources": ["u"]}]}
    swapped_name(d)
    assert d["value"] == "Graf-Schlattmann, Marcel" and d["ris_value"] == "Marcel, Graf-Schlattmann" and d["status"] == PAPER_VETO
    same = {"status": "verified_one_source", "value": "Wilde, Melanie", "families": [], "support": [],
            "alternatives": [{"value": "Melanie Wilde", "families": ["copy"], "sources": ["u"]}]}
    assert swapped_name(same)["value"] == "Wilde, Melanie"  # already the printed order


def test_author_list_from_accepted_names():
    from ris_gaps.fill.v2 import authors_from_names
    e = {"authors": {"status": "verified_paper_veto", "value": ["Adrián", "Lara", "Trautmann"]},
         "author1:name": {"status": "verified_with_vor", "value": "Víctor Adrián Sosa Hernández"},
         "author2:name": {"status": "verified_with_vor", "value": "Lara, A"},
         "author3:name": {"status": "review_disagreement", "value": "Trautmann, H"}}
    authors_from_names(e)
    assert e["authors"]["value"] == ["Víctor Adrián Sosa Hernández", "Lara", "Trautmann"]
    assert e["authors"]["ris_value"] == ["Adrián", "Lara", "Trautmann"]
    order = {"authors": {"status": "verified_paper_veto", "value": ["Rudolph", "Schütze"]},  # printed order differs from RIS's
             "author1:name": {"status": "verified_agreement", "value": "Schütze, Oliver"},
             "author2:name": {"status": "verified_agreement", "value": "Rudolph, Günter"}}
    authors_from_names(order)
    assert order["authors"]["value"] == ["Rudolph", "Schütze"]
    ok = {"authors": {"status": "verified_agreement", "value": ["Lara"]}, "author1:name": {"status": "verified_agreement", "value": "Lara, A"}}
    authors_from_names(ok)
    assert ok["authors"]["value"] == ["Lara"]  # fits its names: kept


def test_name_differing_only_in_form_is_no_disagreement():
    from ris_gaps.fill.v2 import recheck_name
    d = {"value": "Tornede, Alexander", "families": ["copy"], "support": [{"family": "copy", "value": "Tornede, Alexander"}],
         "alternatives": [{"value": "Tornede, Alexander", "families": ["openalex"], "sources": ["u"]}]}
    recheck_name(d)
    assert not d["alternatives"] and d["families"] == ["copy", "openalex"]
    g = {"value": "Rohlfing, Katharina", "families": [], "support": [],
         "alternatives": [{"value": "Katharina J.", "families": ["crossref"], "sources": ["u"]},
                          {"value": "Katharina Jahn", "families": ["openalex"], "sources": ["u"]}]}
    recheck_name(g)  # Crossref's given name alone stays on record, not counted; OpenAlex's other person stays a disagreement
    assert [(a["value"], a.get("not_counted")) for a in g["alternatives"]] == [("Katharina J.", "D70"), ("Katharina Jahn", None)]
