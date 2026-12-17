"""repair_history: the two ways a replayed Telegram chat broke the next turn."""

from __future__ import annotations

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.test import TestModel

from maestarr.agent.history import NOT_DONE, repair_history


def _user(text: str) -> ModelRequest:
    return ModelRequest(parts=[UserPromptPart(content=text)])


def _kinds(messages: list[ModelMessage]) -> list[str]:
    return [type(p).__name__ for m in messages for p in m.parts]


def test_skipped_approval_is_closed_so_a_new_prompt_runs() -> None:
    # The user asked for a download, got Approve/Deny buttons, and typed something else instead.
    history: list[ModelMessage] = [
        _user("The Bear 2. sezon indir"),
        ModelResponse(parts=[ToolCallPart("grab_release", {"guid": "x"}, "call-1")]),
    ]
    agent = Agent(TestModel(call_tools=[]))

    repaired = repair_history(history, new_prompt=True)
    result = agent.run_sync("Ingilizce altyazi da indir", message_history=repaired)

    returns = [p for m in repaired for p in m.parts if isinstance(p, ToolReturnPart)]
    assert [(r.tool_call_id, r.content) for r in returns] == [("call-1", NOT_DONE)]
    assert result.output


def test_open_call_in_an_earlier_turn_is_closed_too() -> None:
    history: list[ModelMessage] = [
        _user("a"),
        ModelResponse(parts=[ToolCallPart("grab_release", {}, "old")]),
        _user("b"),
        ModelResponse(parts=[TextPart("ok")]),
    ]
    repaired = repair_history(history, new_prompt=True)
    assert _kinds(repaired) == ["UserPromptPart", "ToolCallPart", "ToolReturnPart", "UserPromptPart", "TextPart"]


def test_finished_turns_lose_their_thinking() -> None:
    history: list[ModelMessage] = [
        _user("a"),
        ModelResponse(parts=[ThinkingPart("plan", signature="sig-a"), TextPart("done")]),
        _user("b"),
        ModelResponse(parts=[ThinkingPart("only thinking", signature="sig-b")]),
    ]
    repaired = repair_history(history, new_prompt=True)
    assert _kinds(repaired) == ["UserPromptPart", "TextPart", "UserPromptPart"]


def test_resuming_after_approval_keeps_the_current_turn_intact() -> None:
    # Approve/Deny answers continue the turn: its thinking and the call being answered must stay.
    history: list[ModelMessage] = [
        _user("old"),
        ModelResponse(parts=[ThinkingPart("old", signature="s0"), TextPart("hi")]),
        _user("download it"),
        ModelResponse(parts=[ThinkingPart("pick", signature="s1"), ToolCallPart("grab_release", {}, "c1")]),
    ]
    repaired = repair_history(history, new_prompt=False)
    assert _kinds(repaired) == ["UserPromptPart", "TextPart", "UserPromptPart", "ThinkingPart", "ToolCallPart"]


def test_clean_history_is_unchanged() -> None:
    history: list[ModelMessage] = [
        _user("a"),
        ModelResponse(parts=[ToolCallPart("search_library", {}, "c")]),
        ModelRequest(parts=[ToolReturnPart("search_library", [], "c")]),
        ModelResponse(parts=[TextPart("nothing")]),
    ]
    assert repair_history(history, new_prompt=True) == history
