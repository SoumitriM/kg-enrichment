import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
spec = importlib.util.spec_from_file_location("nopdf_stats", ROOT / "scripts" / "nopdf_stats.py")
ns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ns)


def test_answer_rule_order():
    # 1 the publisher's record wins
    assert ns.answer("year", [("vor", "2023"), ("crossref", "2022"), ("openalex", "2022")]) == ("2023", "publisher")
    # 2 two sources agree
    assert ns.answer("year", [("crossref", "2022"), ("openalex", "2022"), ("ris", "2021")]) == ("2022", "two sources agree")
    # 3 one source that isn't OpenAlex
    assert ns.answer("year", [("crossref", "2022"), ("openalex", "2021")]) == ("2022", "one source, not OpenAlex")
    # 4 OpenAlex alone is no answer
    assert ns.answer("year", [("openalex", "2021")]) == (None, None)
