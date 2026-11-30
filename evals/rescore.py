"""Re-score saved eval results with the current scoring rules, without calling the API again."""
import argparse
import json
from pathlib import Path

from evals.run_eval import score_case, summarize

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", help="results/*.json files written by run_eval")
    parser.add_argument("--write", action="store_true", help="overwrite the files with the new scores")
    args = parser.parse_args()

    for path in args.results:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for r in data["results"]:
            # Each saved result keeps the case fields and the model's calls, so it can be re-scored
            r["tool_ok"], r["args_ok"] = score_case(r, r["calls"])
        print(f"\n=== {data['label']} ({path}) ===")
        summarize(data["results"])
        if args.write:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")