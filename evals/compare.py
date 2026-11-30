"""Compare two eval rounds case by case: what got fixed, what broke, what is unstable.

Usage:
    python -m evals.compare v1 v2
    python -m evals.compare v1 v2 --markdown   # also print a table for the README

Result files are found by name: results/{prefix}{version}.json for every eval set,
for example results/hard_v2.json. Runs made with --runs N are compared by pass rate.
"""
import argparse
import json
from pathlib import Path

SETS = {  # display name -> file prefix
    "easy": "",
    "hard": "hard_",
    "very hard": "very_hard_",
    "extreme": "extreme_",
}


def load(path: Path) -> tuple[dict[str, dict], int]:
    """Return the results of one run keyed by case id, and the runs per case."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {r["id"]: r for r in data["results"]}, data.get("runs_per_case", 1)


def pass_rate(result: dict) -> float:
    if "pass_rate" in result:
        return result["pass_rate"]
    return 1.0 if result["tool_ok"] and result["args_ok"] else 0.0


def passed(result: dict) -> bool:
    """Majority vote: the case passes in more than half of its runs."""
    return pass_rate(result) > 0.5


def shown_calls(result: dict) -> list:
    """Show a failing run when there is one, since that is what needs explaining."""
    runs = result.get("runs", [result])
    failing = [run for run in runs if not (run["tool_ok"] and run["args_ok"])]
    return (failing or runs)[0]["calls"]


def compare_set(name: str, base: dict, new: dict) -> dict:
    # Compare only cases present in both runs (e.g. v1 included the held-out cases)
    common = sorted(base.keys() & new.keys())

    fixed = [cid for cid in common if not passed(base[cid]) and passed(new[cid])]
    broken = [cid for cid in common if passed(base[cid]) and not passed(new[cid])]
    still = [cid for cid in common if not passed(base[cid]) and not passed(new[cid])]
    unstable = [cid for cid in common if 0 < pass_rate(new[cid]) < 1]

    base_passed = sum(passed(base[cid]) for cid in common)
    new_passed = sum(passed(new[cid]) for cid in common)
    print(f"\n=== {name} ===")
    print(f"passed: {base_passed}/{len(common)} -> {new_passed}/{len(common)}")
    for label, ids in (("fixed", fixed), ("broken", broken), ("still failing", still), ("unstable", unstable)):
        for cid in ids:
            rates = f"{pass_rate(base[cid]):.0%} -> {pass_rate(new[cid]):.0%}"
            print(f"  {label:<14} {cid} ({rates}): {shown_calls(new[cid])}")
    return {
        "name": name,
        "base": base_passed,
        "new": new_passed,
        "total": len(common),
        "fixed": len(fixed),
        "broken": len(broken),
        "unstable": len(unstable),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", help="version label of the earlier round, e.g. v1")
    parser.add_argument("new", help="version label of the later round, e.g. v2")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--markdown", action="store_true", help="print a summary table for the README")
    args = parser.parse_args()

    rows = []
    for name, prefix in SETS.items():
        base_path = Path(args.results_dir) / f"{prefix}{args.base}.json"
        new_path = Path(args.results_dir) / f"{prefix}{args.new}.json"
        if not (base_path.exists() and new_path.exists()):
            print(f"\n(skipping {name}: {base_path} or {new_path} not found)")
            continue
        (base, base_runs), (new, new_runs) = load(base_path), load(new_path)
        if base_runs != new_runs:
            print(f"\nNote: {name} compares {base_runs} run(s) per case with {new_runs}.")
        rows.append(compare_set(name, base, new))

    if rows:
        print(f"\nTOTAL: fixed {sum(r['fixed'] for r in rows)}, broken {sum(r['broken'] for r in rows)}, "
              f"unstable in {args.new}: {sum(r['unstable'] for r in rows)}")

    if args.markdown and rows:
        print(f"\n| Set | {args.base} | {args.new} | Fixed | Broken | Unstable |")
        print("|---|---|---|---|---|---|")
        for r in rows:
            print(f"| {r['name']} | {r['base']}/{r['total']} | {r['new']}/{r['total']} "
                  f"| {r['fixed']} | {r['broken']} | {r['unstable']} |")