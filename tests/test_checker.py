from ris_gaps.checker import check_author, check_record, resolve, split_pages
from ris_gaps.spec import load_spec

SPEC = load_spec()


def fields(entries):
    return {e["field"] for e in entries}


def article(**overrides):
    rec = {
        "_id": "1", "type": "journal_article", "year": "2020", "title": "A paper",
        "author": [{"first_name": "Heike", "last_name": "Trautmann", "full_name": "Trautmann, Heike",
                    "orcid": "0000-0002-9788-8282", "id": "100740"}],
        "doi": "10.1/x", "publication": "Some Journal",
        "publication_identifier": {"issn": ["1234-5678"]},
        "volume": "3", "issue": "2", "page": "411–425", "publisher": "Springer",
        "language": [{"iso": "eng"}], "abstract": [{"text": "Text", "lang": "eng"}],
        "keyword": ["optimization"],
    }
    rec.update(overrides)
    return rec


def test_complete_article_has_no_required_gaps():
    r = check_record(article(), SPEC)
    assert r["missing_required"] == []
    assert r["completeness"] == 1.0


def test_missing_fields_are_reported():
    rec = article()
    for key in ("doi", "abstract", "keyword", "issue"):
        del rec[key]
    r = check_record(rec, SPEC)
    assert fields(r["missing_required"]) == {"doi", "abstract", "keywords", "issue"}
    assert r["completeness"] < 1.0


def test_blank_values_count_as_missing():
    r = check_record(article(volume="   ", publication_identifier={"issn": []}, intvolume="  "), SPEC)
    assert {"volume", "issn"} <= fields(r["missing_required"])


def test_pages_and_article_number():
    assert split_pages("411–425") == ("411", "425")
    assert split_pages("12") == ("12", None)
    r = check_record(article(page="12"), SPEC)
    assert fields(r["missing_required"]) == {"last page (or article number)"}
    r = check_record(article(page=None, article_number="e123"), SPEC)
    assert r["missing_required"] == []


def test_undetermined_language_is_missing():
    r = check_record(article(language=[{"iso": "und"}]), SPEC)
    assert fields(r["missing_required"]) == {"language"}


def test_type_specific_rules():
    chapter = article(type="book_chapter")
    del chapter["publication_identifier"]
    r = check_record(chapter, SPEC)
    missing = fields(r["missing_required"])
    assert "isbn" in missing and "editors" in missing
    assert "issn" not in missing and "issue" not in missing


def test_author_checks():
    a = check_author({"first_name": "H.", "last_name": "Trautmann"}, 1, SPEC)
    assert fields(a["missing"]) == {"orcid", "affiliation at time of publication"}
    assert a["issues"][0]["field"] == "full name"
    b = check_author({"last_name": "Trautmann"}, 2, SPEC)
    assert "full name" in fields(b["missing"])


def test_resolve_paths():
    rec = {"abstract": [{"text": "a"}, {"text": ""}], "publication_identifier": {"isbn": ["x"]}}
    assert resolve(rec, "abstract[].text") == ["a"]
    assert resolve(rec, "publication_identifier.isbn") == [["x"]]
    assert resolve(rec, "missing.path") == []
