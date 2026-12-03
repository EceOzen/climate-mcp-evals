"""Reusable tool-use loop: run a conversation until the model answers, recording every tool call."""
import json
from bridge.run import MAX_TURNS, MODEL, STRICT_TOOLS, co, run_tool
import cohere


async def run_agent(client, tools: list[dict], messages: list[dict], model: str = MODEL) -> tuple[list[dict], str | None]:
    """Run the tool-use loop.

    Returns (trace, answer). The trace lists every tool call with its arguments
    and result; answer is None if the model never stopped calling tools.
    """
    trace = []
    for _ in range(MAX_TURNS):
        try:
            response = co.chat(model=model, messages=messages, tools=tools, temperature=0, strict_tools=STRICT_TOOLS)
        except cohere.errors.UnprocessableEntityError as e:
            # The model produced a tool call the API could not parse; record it as a failed case
            trace.append({"tool": None, "error": f"invalid tool generation: {e.body}"})
            return trace, None
        
        if not response.message.tool_calls:
            answer = "".join(item.text for item in response.message.content if item.type == "text")
            return trace, answer

        messages.append(response.message)
        for tc in response.message.tool_calls:
            result = await run_tool(client, tc)
            trace.append({
                "tool": tc.function.name,
                "args": json.loads(tc.function.arguments),
                "result": result,
            })
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": [{"type": "document", "document": {"data": json.dumps(result)}}],
            })
    return trace, None