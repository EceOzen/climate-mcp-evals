"""Run end-to-end cases through the full agent loop and grade the answers with an LLM judge."""
import argparse
import json
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import anyio
import yaml
from mcp import Client

from bridge.agent import run_agent
from bridge.run import MODEL, server, to_cohere_tools
from evals.judge import JUDGE_MODEL, judge
from bridge.prompts import system_prompt

SECONDS_PER_CHAT_CALL = 3.5  # trial key allows about 20 chat calls per minute


def summarize(results: list[dict]) -> None:
    passed = sum(r["judgement"]["passed"] for r in results)
    print(f"\nPassed {passed}/{len(results)} cases")

    met, total = Counter(), Counter()
    for r in results:
        for v in r["judgement"]["criteria"]:
            total[v["id"]] += 1
            met[v["id"]] += v["met"]
    print(f"\n{'criterion':<24}{'met':>8}")
    for key in sorted(total):
        print(f"{key:<24}{met[key]:>4}/{total[key]:<4}")

    print("\nFailures:")
    for r in results:
        if not r["judgement"]["passed"]:
            failed = [v for v in r["judgement"]["criteria"] if not v["met"]]
            print(f"  {r['id']}: " + "; ".join(f"{v['id']}: {v['reason']}" for v in failed))


async def main(cases_path: str, out_path: str, label: str) -> None:
    cases = yaml.safe_load(Path(cases_path).read_text(encoding="utf-8"))
    today = date.today().isoformat()

    results = []
    async with Client(server) as client:
        tools = to_cohere_tools((await client.list_tools()).tools)

        for i, case in enumerate(cases):
            messages = [
                {"role": "system", "content": system_prompt(today)},
                {"role": "user", "content": case["question"]},
            ]
            trace, answer = await run_agent(client, tools, messages)
            judgement = judge(case["question"], trace, answer, case.get("rubric", {}))
            results.append({**case, "trace": trace, "answer": answer, "judgement": judgement})
            print(f"[{i + 1}/{len(cases)}] {case['id']}: {'PASS' if judgement['passed'] else 'FAIL'} "
                  f"({len(trace)} tool calls)")

            # Agent turns (tool calls + final answer, roughly) plus one judge call
            time.sleep(SECONDS_PER_CHAT_CALL * (len(trace) + 2))

    summarize(results)
    Path(out_path).parent.mkdir(exist_ok=True)
    Path(out_path).write_text(json.dumps({
        "label": label,
        "agent_model": MODEL,
        "judge_model": JUDGE_MODEL,
        "today": today,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "results": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default="evals/e2e_judge.yaml")
    parser.add_argument("--out", default="results/judge_v1.json")
    parser.add_argument("--label", default="judge v1")
    args = parser.parse_args()
    anyio.run(main, args.cases, args.out, args.label)