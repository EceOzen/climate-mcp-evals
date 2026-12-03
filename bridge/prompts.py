"""System prompt shared by the agent, the demo and both eval runners."""


def system_prompt(today: str) -> str:
    """Return the agent's system prompt for the given date (YYYY-MM-DD)."""
    return f"Today is {today}."