"""Compare two eval rounds case by case: what got fixed, what broke, what still fails.

Usage:
    python -m evals.compare v1 v2
    python -m evals.compare v1 v2 --markdown   # also print a table for the README

Result files are found by name: results/{prefix}{version}.json for every eval set,
for example results/hard_v2.json.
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


def load(path: Path) -> dict[str, dict]:
    """Return the results of one run, keyed by case id."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {r["id"]: r for r in data["results"]}


def passed(result: dict) -> bool:
    return result["tool_ok"] and result["args_ok"]


def compare_set(name: str, base: dict, new: dict) -> dict:
    # Compare only cases present in both runs (e.g. v1 included the held-out cases)
    common = base.keys() & new.keys()
    base = {cid: r for cid, r in base.items() if cid in common}
    new = {cid: r for cid, r in new.items() if cid in common}

    fixed = [cid for cid in base if cid in new and not passed(base[cid]) and passed(new[cid])]
    broken = [cid for cid in base if cid in new and passed(base[cid]) and not passed(new[cid])]
    still = [cid for cid in base if cid in new and not passed(base[cid]) and not passed(new[cid])]

    print(f"\n=== {name} ===")
    print(f"passed: {sum(map(passed, base.values()))}/{len(base)} -> {sum(map(passed, new.values()))}/{len(new)}")
    for label, ids in (("fixed", fixed), ("broken", broken), ("still failing", still)):
        for cid in ids:
            print(f"  {label:<14} {cid}: {new[cid]['calls']}")
    return {
        "name": name,
        "base": sum(map(passed, base.values())),
        "new": sum(map(passed, new.values())),
        "total": len(new),
        "fixed": len(fixed),
        "broken": len(broken),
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
        rows.append(compare_set(name, load(base_path), load(new_path)))

    if rows:
        print(f"\nTOTAL: fixed {sum(r['fixed'] for r in rows)}, broken {sum(r['broken'] for r in rows)}")

    if args.markdown and rows:
        print(f"\n| Set | {args.base} | {args.new} | Fixed | Broken |")
        print("|---|---|---|---|---|")
        for r in rows:
            print(f"| {r['name']} | {r['base']}/{r['total']} | {r['new']}/{r['total']} | {r['fixed']} | {r['broken']} |")