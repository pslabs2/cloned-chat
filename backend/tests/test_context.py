import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.config import Settings
from app.context import ContextBudgetExceeded, fit_context


def test_context_budget_drops_older_messages_but_keeps_current_and_tool_pairs():
    settings = Settings(
        context_window_characters=1600,
        context_output_reserve_characters=0,
        context_tool_reserve_characters=0,
    )
    old = HumanMessage(content="old " * 400)
    current = HumanMessage(content="current")
    call = AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "call_1"}])
    result = ToolMessage(content="result", tool_call_id="call_1")
    system = SystemMessage(content="system")
    assert fit_context([system, old, current, call, result], None, [], settings) == [
        system,
        current,
        call,
        result,
    ]


def test_context_budget_never_silently_truncates_current_message():
    settings = Settings(
        context_window_characters=100,
        context_output_reserve_characters=0,
        context_tool_reserve_characters=0,
    )
    with pytest.raises(ContextBudgetExceeded):
        fit_context([HumanMessage(content="x" * 1000)], None, [], settings)
