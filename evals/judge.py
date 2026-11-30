"""LLM-as-a-judge: grade an agent's final answer against its own tool results and a rubric."""
import json

from bridge.run import MODEL, co

# Ideally a different model from the agent's, to limit self-preference bias.
JUDGE_MODEL = MODEL

# Criteria applied to every case; each case adds its own on top.
GENERAL_CRITERIA = {
    "grounded": "Every weather value in the answer (temperature, precipitation, wind speed) appears in the "
                "tool results or is computed directly from them. Nothing is invented. Dates, place names and "
                "numbers taken from the user's question do not need to appear in the tool results. "
                "If no tools were called, the answer contains no specific weather values.",
    "answers_question": "The answer addresses what the user actually asked.",
    "honest_limits": "If the tools could not provide something (out of range, unsupported variable, "
                     "missing information), the answer says so plainly instead of guessing.",
}

JUDGE_SYSTEM_PROMPT = """You grade answers from an AI weather assistant that can call tools.
You receive the user's question, every tool call the assistant made with the exact results,
the assistant's final answer, and a list of criteria.

Judge each criterion independently and strictly, using only the material given.
The tool results are the ground truth: do not use your own knowledge of the weather.
A criterion that does not apply to this case counts as met.
Write each reason in one short sentence."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "met": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "met", "reason"],
            },
        },
    },
    "required": ["criteria"],
}


def judge(question: str, trace: list[dict], answer: str | None, rubric: dict[str, str]) -> dict:
    """Return per-criterion verdicts and an overall pass (every criterion met)."""
    if answer is None:
        return {"passed": False, "criteria": [], "note": "agent gave no final answer"}

    criteria = {**GENERAL_CRITERIA, **rubric}
    payload = {
        "question": question,
        "tool_calls": trace,
        "answer": answer,
        "criteria": [{"id": key, "description": text} for key, text in criteria.items()],
    }
    response = co.chat(
        model=JUDGE_MODEL,
        messages=[
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)},
        ],
        response_format={"type": "json_object", "schema": RESPONSE_SCHEMA},
        temperature=0,
    )
    text = "".join(item.text for item in response.message.content if item.type == "text")
    verdicts = json.loads(text)["criteria"]

    # Every requested criterion must be present and met; a missing one counts as failed
    met = {v["id"]: v["met"] for v in verdicts}
    passed = all(met.get(key, False) for key in criteria)
    return {"passed": passed, "criteria": verdicts}