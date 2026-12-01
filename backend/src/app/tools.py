"""Tools the chat agent can call.

Add a tool by defining a `@tool`-decorated function and listing it in `TOOLS`; the
agent's docstring-derived schema is what the model sees, so keep docstrings precise.
"""

from datetime import UTC, datetime

from langchain_core.tools import BaseTool, tool


@tool
def get_current_time() -> str:
    """Return the current date and time in UTC (ISO 8601)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


TOOLS: list[BaseTool] = [get_current_time]
