import sys
import json
import anyio
from mcp import Client, StdioServerParameters
import os
from datetime import date

import cohere
from dotenv import load_dotenv
from bridge.prompts import system_prompt

load_dotenv()  # reads COHERE_API_KEY from .env
co = cohere.ClientV2(api_key=os.environ["COHERE_API_KEY"], log_warning_experimental_features=False)
MODEL = "command-a-plus-05-2026"
STRICT_TOOLS = False  # force tool calls to follow the JSON Schema (Cohere Chat API v2)
MAX_TURNS = 5  # safety limit against endless tool loops

server = StdioServerParameters(
    command=sys.executable,          # same Python that runs this script (the conda env)
    args=["server/server.py"],
)

# Cohere's strict mode rejects some JSON Schema keywords. The server still
# enforces them, so they are only removed from the copy sent to Cohere.
STRICT_UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"}


def strip_keywords(schema, keywords: set[str]):
    """Return a copy of a JSON Schema without the given keywords, at any depth."""
    if isinstance(schema, dict):
        return {k: strip_keywords(v, keywords) for k, v in schema.items() if k not in keywords}
    if isinstance(schema, list):
        return [strip_keywords(item, keywords) for item in schema]
    return schema

def to_cohere_tools(mcp_tools) -> list[dict]:
    """Convert MCP tool definitions to Cohere's tool format."""
    cohere_tools = []
    for tool in mcp_tools:
        cohere_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": (
                    strip_keywords(tool.input_schema, STRICT_UNSUPPORTED)
                    if STRICT_TOOLS
                    else tool.input_schema
                ),
            },
        })

    return cohere_tools

def _text_of(result) -> str:
    """Join the text blocks of an MCP tool result."""
    return "".join(block.text for block in result.content if hasattr(block, "text"))


async def run_tool(client, tool_call) -> dict:
    """Execute one Cohere tool call on the MCP server and return its result."""
    name = tool_call.function.name
    try:
        args = json.loads(tool_call.function.arguments)
    except json.JSONDecodeError:
        return {"error": f"Arguments for {name} were not valid JSON: {tool_call.function.arguments}"}

    result = await client.call_tool(name, args)
    if result.is_error:
        # Pass the server's reason through, so the model can correct its call
        return {"error": _text_of(result) or f"Tool {name} failed"}
    if result.structured_content is not None:
        return result.structured_content
    # Fall back to the text blocks when the server sends no structured content
    text = _text_of(result)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"result": text}

async def main() -> None:
    async with Client(server) as client:
        result = await client.list_tools()
        cohere_tools = to_cohere_tools(result.tools)

        messages = [
            {"role": "system", "content": system_prompt(date.today().isoformat())},
            {"role": "user", "content": "Will it rain in Ankara tomorrow?"},
        ]

        for turn in range(MAX_TURNS):
            response = co.chat(model=MODEL, messages=messages, tools=cohere_tools)

            if not response.message.tool_calls:
                answer = "".join(item.text for item in response.message.content if item.type == "text")
                print("\nAnswer:", answer)
                return

            messages.append(response.message)
            for tc in response.message.tool_calls:
                print(f"[turn {turn}] {tc.function.name} {tc.function.arguments}")
                tool_result = await run_tool(client, tc)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": [{"type": "document", "document": {"data": json.dumps(tool_result)}}],
                })

        print("Stopped: reached MAX_TURNS without a final answer.")
        
if __name__ == "__main__":
    anyio.run(main)