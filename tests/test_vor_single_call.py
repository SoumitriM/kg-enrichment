import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("vsc", Path(__file__).parent.parent / "scripts" / "vor_single_call.py")
vsc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vsc)


def test_compare_outcomes():
    tasks = [{"key": k} for k in ("a", "b", "c", "d", "e")]
    agent = {"values": {"a": {"value": ["X  Univ", "Y"]}, "b": {"value": "1"}, "c": {"value": "2"}}}
    mine = {"values": {"a": {"value": ["y", "x univ"]}, "b": {"value": "3"}, "d": {"value": "4"}}}
    assert dict(vsc.compare(tasks, mine, agent)) == {
        "a": "same", "b": "different", "c": "only agent found", "d": "only single call found", "e": "both not found"}
