from ris_gaps.fill.agreement import AGREED, AGREED_VOR, BY_VOR, REVIEW_DISAGREE
from ris_gaps.fill.apis import AFFILIATION, PAGE_FIRST, PAGE_LAST
from ris_gaps.fill.v2 import decide_strict, pdf_confirms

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
