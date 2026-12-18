"""The vor-checker step as one model call per paper, the way the Anthropic API would run it: no tools, no web,
the task file in, JSON out. Prompt caching: the rules (system prompt, about 3.3k tokens) are cached and read by
every later call; the per-paper text is unique, so caching cannot help it. With the API, put cache_control only on
the system prompt (1h TTL for the Batch API): the paper text is then plain input (1x) instead of a cache write (2x
at the 1h TTL that `claude -p` uses), about $0.030 instead of $0.045 per paper on Sonnet. In dev it runs through `claude -p` (Pro plan) with Claude Code's own system prompt,
tools, hooks and settings switched off, and records tokens and the API-rate cost of each call.

Writes <run>/single_call/<id>.vor.json (single_call_<model>/ for other models) (same format as the agent's results/<id>.vor.json, which it never touches)
and <id>.usage.json, then compares every task with the agent's answer.

    uv run python scripts/vor_single_call.py --run output/runs/opt-20papers [--model sonnet] [ids...]
"""
import argparse
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / ".claude" / "agents" / "vor-checker.md"
SINGLE_CALL = """

## Single-call mode (overrides everything above about tools, files and the web)

You have no tools: you cannot open the PDF, search or fetch pages. The user message is the task file. Use only its
`pdf_text`. A value that is not in `pdf_text` goes under `not_found` with the reason. Every value you give is from
the PDF: `source_type` "paper_pdf", `source_url` = `local_pdf_source`. Do not write a file: return the output
object itself (`ris_id`, `pdf_url` = `local_pdf_source`, `values`, `not_found`, `fetches_used` 0, `opened_pdf` false).
"""
SCHEMA = {"type": "object", "required": ["ris_id", "values", "not_found"],
          "properties": {"ris_id": {"type": "string"}, "pdf_url": {"type": ["string", "null"]},
                         "values": {"type": "object"}, "not_found": {"type": "object"},
                         "fetches_used": {"type": "integer"}, "opened_pdf": {"type": "boolean"}}}


def system_prompt() -> str:
    return AGENT.read_text(encoding="utf-8").split("---", 2)[2].strip() + SINGLE_CALL  # drop the agent frontmatter


def call(task: dict | str, model: str, system: str, schema: dict = SCHEMA) -> dict:
    """One `claude -p` call: Claude Code's prompt replaced, no tools, no settings/hooks/MCP/skills, JSON schema out."""
    cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--tools", "", "--system-prompt", system,
           "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands",
           "--json-schema", json.dumps(schema)]
    r = subprocess.run(cmd, input=task if isinstance(task, str) else json.dumps(task, ensure_ascii=False), capture_output=True, text=True,
                       timeout=600, cwd="/tmp")  # outside the repo: no CLAUDE.md or project settings
    if r.returncode:
        raise RuntimeError(r.stderr[-500:] or r.stdout[-500:])
    return json.loads(r.stdout)


def norm(v) -> str:
    """A value for comparison: case, spacing and list order ignored."""
    if isinstance(v, list):
        return json.dumps(sorted(norm(x) for x in v))
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def compare(tasks: list[dict], mine: dict, agent: dict) -> list[tuple[str, str]]:
    """(key, outcome) per task: same, different, only agent found, only single call found, both not found."""
    out = []
    for t in tasks:
        a, m = (agent.get("values") or {}).get(t["key"]), (mine.get("values") or {}).get(t["key"])
        out.append((t["key"], "both not found" if not a and not m else "only agent found" if not m
                    else "only single call found" if not a
                    else "same" if norm(a.get("value")) == norm(m.get("value")) else "different"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, default=ROOT / "output/runs/opt-20papers")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    out_dir = a.run / ("single_call" if a.model == "sonnet" else f"single_call_{a.model}")
    out_dir.mkdir(exist_ok=True)
    ids = a.ids or sorted(p.stem for p in (a.run / "tiebreak").glob("*.json"))
    tasks = {i: json.loads((a.run / "tiebreak" / f"{i}.json").read_text(encoding="utf-8")) for i in ids}
    todo = [i for i in ids if tasks[i].get("tasks") and tasks[i].get("pdf_text")]
    for i in sorted(set(ids) - set(todo)):
        print(f"{i}: skipped ({'no tasks' if not tasks[i].get('tasks') else 'no PDF text: needs the agent'})")
    system = system_prompt()

    def one(rid: str) -> tuple[str, dict]:
        t0 = time.time()
        res = call(tasks[rid], a.model, system)
        vor = res.get("structured_output") or {}
        (out_dir / f"{rid}.vor.json").write_text(json.dumps(vor, ensure_ascii=False, indent=1), encoding="utf-8")
        usage = {"model": a.model, "cost_usd": res.get("total_cost_usd"), "seconds": round(time.time() - t0, 1),
                 "usage": res.get("usage"), "is_error": res.get("is_error")}
        (out_dir / f"{rid}.usage.json").write_text(json.dumps(usage, indent=1), encoding="utf-8")
        return rid, usage

    results = {}
    # the first call alone puts the shared rules (system prompt) in the prompt cache; the others then read them
    # at a tenth of the price instead of each writing them (calls started together all miss the cache)
    with ThreadPoolExecutor(a.parallel) as pool:
        for rid, usage in [one(todo[0])] + list(pool.map(one, todo[1:])) if todo else []:
            results[rid] = usage
            print(f"{rid}: ${usage['cost_usd']:.4f}, {usage['seconds']} s")

    counts, diffs = {}, []
    for rid in todo:
        agent_path = a.run / "results" / f"{rid}.vor.json"
        if not agent_path.exists():
            continue
        mine = json.loads((out_dir / f"{rid}.vor.json").read_text(encoding="utf-8"))
        for key, outcome in compare(tasks[rid]["tasks"], mine, json.loads(agent_path.read_text(encoding="utf-8"))):
            counts[outcome] = counts.get(outcome, 0) + 1
            if outcome not in ("same", "both not found"):
                diffs.append(f"  {rid} {key}: {outcome}")
    cost = sum(u["cost_usd"] or 0 for u in results.values())
    print(f"\n{len(todo)} papers, ${cost:.2f} at API rates (${cost / max(len(todo), 1):.3f} per paper), "
          f"{sum(u['seconds'] for u in results.values()):.0f} s of calls")
    print("vs the agent:", counts)
    print("\n".join(diffs))


if __name__ == "__main__":
    main()
