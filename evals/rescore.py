"""Re-score saved eval results with the current scoring rules, without calling the API again."""
import argparse
import json
from pathlib import Path

from evals.run_eval import aggregate, score_case, summarize

CASE_ONLY_KEYS = {"runs", "pass_rate", "calls", "tool_ok", "args_ok"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", help="results/*.json files written by run_eval")
    parser.add_argument("--write", action="store_true", help="overwrite the files with the new scores")
    args = parser.parse_args()

    for path in args.results:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rescored = []
        for r in data["results"]:
            case = {k: v for k, v in r.items() if k not in CASE_ONLY_KEYS}
            # Older files have one run per case and no "runs" list
            runs = r.get("runs") or [{"calls": r["calls"]}]
            for run in runs:
                run["tool_ok"], run["args_ok"] = score_case(case, run["calls"])
            rescored.append(aggregate(case, runs))
        data["results"] = rescored

        print(f"\n=== {data['label']} ({path}) ===")
        summarize(rescored)
        if args.write:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")