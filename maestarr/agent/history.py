"""Make a stored conversation safe to send to the model again.

A Telegram chat is one long conversation that is replayed on every message, so
two things in it broke later turns:

- Thinking blocks from earlier turns. Anthropic signs each one against the
  conversation it was written in; once the prefix differs (a new system prompt,
  another model) the API rejects the whole request with "Invalid `signature` in
  `thinking` block". Only the turn still in progress needs its thinking, so
  blocks from finished turns are dropped.
- Tool calls that never got a result: an approval the user skipped by typing a
  new message, or a turn cut off mid-tool. pydantic-ai refuses a new prompt after
  them ("message history contains unprocessed tool calls"), so each one gets a
  result saying it was not done.
"""

from __future__ import annotations

from dataclasses import replace

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

NOT_DONE = "Not done: the user sent a new message instead of answering, so this action was dropped."


def _answered(messages: list[ModelMessage]) -> set[str]:
    return {
        p.tool_call_id
        for m in messages
        if isinstance(m, ModelRequest)
        for p in m.parts
        if isinstance(p, (ToolReturnPart, RetryPromptPart))
    }


def repair_history(history: list[ModelMessage], *, new_prompt: bool) -> list[ModelMessage]:
    """Drop finished turns' thinking and close tool calls left without a result.

    With ``new_prompt`` False (resuming after approvals) the last response's open
    calls are the ones being answered now, so they and that turn's thinking stay.

    >>> from pydantic_ai.messages import TextPart
    >>> h = [ModelRequest(parts=[UserPromptPart(content="hi")]),
    ...      ModelResponse(parts=[ThinkingPart(content="hm", signature="s"), ToolCallPart("grab", {}, "c1")])]
    >>> out = repair_history(h, new_prompt=True)
    >>> [type(p).__name__ for m in out for p in m.parts]
    ['UserPromptPart', 'ToolCallPart', 'ToolReturnPart']
    >>> [type(p).__name__ for m in repair_history(h, new_prompt=False) for p in m.parts]
    ['UserPromptPart', 'ThinkingPart', 'ToolCallPart']
    """
    # The turn in progress starts at the last user prompt; before a new prompt every turn is finished.
    current = len(history)
    if not new_prompt:
        for i in range(len(history) - 1, -1, -1):
            m = history[i]
            if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts):
                current = i
                break
    last = len(history) - 1
    answered = _answered(history)
    out: list[ModelMessage] = []
    for i, m in enumerate(history):
        if isinstance(m, ModelResponse):
            if i < current and any(isinstance(p, ThinkingPart) for p in m.parts):
                parts = [p for p in m.parts if not isinstance(p, ThinkingPart)]
                if not parts:
                    continue
                m = replace(m, parts=parts)
            open_calls = [p for p in m.parts if isinstance(p, ToolCallPart) and p.tool_call_id not in answered]
            out.append(m)
            if open_calls and (new_prompt or i != last):
                out.append(ModelRequest(parts=[
                    ToolReturnPart(tool_name=p.tool_name, content=NOT_DONE, tool_call_id=p.tool_call_id)
                    for p in open_calls
                ]))
        else:
            out.append(m)
    return out
