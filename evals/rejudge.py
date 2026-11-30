"""Re-grade saved end-to-end answers with the current judge, without running the agent again."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from evals.judge import JUDGE_MODEL, judge
from evals.run_judge import SECONDS_PER_CHAT_CALL, summarize

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", help="a results/judge_*.json file written by run_judge")
    parser.add_argument("--out", required=True, help="where to write the re-graded results")
    parser.add_argument("--label", required=True)
    args = parser.parse_args()

    data = json.loads(Path(args.results).read_text(encoding="utf-8"))
    for i, r in enumerate(data["results"]):
        # The trace and answer stay as recorded; only the judgement is redone
        r["judgement"] = judge(r["question"], r["trace"], r["answer"], r.get("rubric", {}))
        print(f"[{i + 1}/{len(data['results'])}] {r['id']}: {'PASS' if r['judgement']['passed'] else 'FAIL'}")
        time.sleep(SECONDS_PER_CHAT_CALL)

    summarize(data["results"])
    data.update({
        "label": args.label,
        "judge_model": JUDGE_MODEL,
        "regraded_from": args.results,
        "regraded_at": datetime.now().isoformat(timespec="seconds"),
    })
    Path(args.out).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved to {args.out}")