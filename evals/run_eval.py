"""Run tool-selection evals against the MCP server with a Cohere model."""
import argparse
import json
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import anyio
import yaml
from mcp import Client

from bridge.run import MODEL, co, server, to_cohere_tools, STRICT_TOOLS
from bridge.prompts import system_prompt

TODAY = "2026-11-26"  # fixed so that expected dates never change (a Thursday)
SYSTEM_PROMPT = system_prompt(TODAY)
COORD_TOLERANCE = 0.5  # Open-Meteo snaps to grid points, so allow small offsets
SECONDS_BETWEEN_CALLS = 3.5  # trial key allows about 20 chat calls per minute


def normalize(text) -> str:
    """Lowercase and strip accents so 'İzmir' and 'Izmir' compare equal."""
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def values_match(expected, actual) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected == actual
    if isinstance(expected, (int, float)):
        return isinstance(actual, (int, float)) and abs(expected - actual) <= COORD_TOLERANCE
    if isinstance(expected, list):
        return isinstance(actual, list) and sorted(map(normalize, expected)) == sorted(map(normalize, actual))
    return normalize(expected) == normalize(actual)


def args_match(expected_args: dict, actual_args: dict) -> bool:
    """Check only the arguments the case specifies; extra arguments are fine."""
    return all(
        key in actual_args and values_match(value, actual_args[key])
        for key, value in expected_args.items()
    )


def score_case(case: dict, calls: list[dict]) -> tuple[bool, bool]:
    """Return (tool_ok, args_ok) for one case, given the model's first-turn calls."""
    if "expected_calls" in case:
        remaining = list(calls)
        tool_ok = args_ok = True
        for expected in case["expected_calls"]:
            exp_args = expected.get("args", {})
            same_tool = [c for c in remaining if c["tool"] == expected["tool"]]
            if not same_tool:
                tool_ok = args_ok = False
                continue
            # Prefer a call whose arguments also match, so two calls to the
            # same tool are paired with the right locations
            match = next((c for c in same_tool if args_match(exp_args, c["args"])), same_tool[0])
            remaining.remove(match)
            if not args_match(exp_args, match["args"]):
                args_ok = False
        return tool_ok, args_ok

    # acceptable_tools lists every first call that counts as correct (None = no tool)
    allowed = case.get("acceptable_tools", [case.get("expected_tool")])
    if not calls:
        ok = None in allowed
        return ok, ok
    first = calls[0]
    if first["tool"] not in allowed:
        return False, False
    # expected_args_any lists alternative argument sets; any one of them is enough
    options = case.get("expected_args_any") or [case.get("expected_args", {})]
    return True, any(args_match(option, first["args"]) for option in options)


def first_turn_calls(question: str, tools: list[dict]) -> list[dict]:
    """Ask the model once and return the tool calls it makes in its first turn."""
    response = co.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        tools=tools,
        temperature=0,
        strict_tools=STRICT_TOOLS,
    )
    return [
        {"tool": tc.function.name, "args": json.loads(tc.function.arguments)}
        for tc in response.message.tool_calls or []
    ]


def aggregate(case: dict, runs: list[dict]) -> dict:
    """Combine repeated runs of one case into a single result.

    A case counts as passing when most of its runs pass. pass_rate keeps the
    full picture, so a case that passes 2 of 3 times shows up as unstable.
    """
    passes = sum(run["tool_ok"] and run["args_ok"] for run in runs)
    majority = len(runs) // 2 + 1
    return {
        **case,
        "runs": runs,
        "pass_rate": passes / len(runs),
        "calls": runs[0]["calls"],
        "tool_ok": sum(run["tool_ok"] for run in runs) >= majority,
        "args_ok": sum(run["args_ok"] for run in runs) >= majority,
    }


def summarize(results: list[dict]) -> None:
    categories = sorted({r["category"] for r in results})
    print(f"\n{'category':<24}{'tool':>10}{'args':>10}{'unstable':>10}")
    for cat in categories + ["ALL"]:
        rows = results if cat == "ALL" else [r for r in results if r["category"] == cat]
        tool = sum(r["tool_ok"] for r in rows)
        args = sum(r["args_ok"] for r in rows)
        unstable = sum(0 < r.get("pass_rate", 1) < 1 for r in rows)
        print(f"{cat:<24}{tool:>5}/{len(rows):<4}{args:>5}/{len(rows):<4}{unstable:>6}")
    print("\nFailures and unstable cases:")
    for r in results:
        rate = r.get("pass_rate", 1.0 if r["tool_ok"] and r["args_ok"] else 0.0)
        if rate < 1:
            runs = r.get("runs", [r])
            failing = next(run["calls"] for run in runs if not (run["tool_ok"] and run["args_ok"]))
            print(f"  {r['id']} (passed {rate:.0%} of runs): got {failing}")


async def main(case_paths: list[str], out_path: str, label: str, n_runs: int) -> None:
    cases = []
    for path in case_paths:
        cases += yaml.safe_load(Path(path).read_text(encoding="utf-8"))

    async with Client(server) as client:
        tools = to_cohere_tools((await client.list_tools()).tools)

    results = []
    for i, case in enumerate(cases):
        runs = []
        for _ in range(n_runs):
            calls = first_turn_calls(case["question"], tools)
            tool_ok, args_ok = score_case(case, calls)
            runs.append({"calls": calls, "tool_ok": tool_ok, "args_ok": args_ok})
            time.sleep(SECONDS_BETWEEN_CALLS)
        result = aggregate(case, runs)
        results.append(result)
        marks = "".join("." if run["tool_ok"] and run["args_ok"] else "F" for run in runs)
        print(f"[{i + 1}/{len(cases)}] {case['id']}: {marks}")

    summarize(results)
    Path(out_path).parent.mkdir(exist_ok=True)
    Path(out_path).write_text(json.dumps({
        "label": label,
        "model": MODEL,
        "strict_tools": STRICT_TOOLS,
        "today": TODAY,
        "cases": case_paths,
        "runs_per_case": n_runs,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "results": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="+", default=["evals/cases.yaml"])
    parser.add_argument("--out", default="results/v1.json")
    parser.add_argument("--label", default="v1 baseline")
    parser.add_argument("--runs", type=int, default=1, help="repeat each case this many times")
    args = parser.parse_args()
    anyio.run(main, args.cases, args.out, args.label, args.runs)