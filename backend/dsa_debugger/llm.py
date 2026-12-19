"""LLM access behind a small interface.

Two methods are all the agent needs:
- structured(): ask for an answer that must fit a Pydantic schema
- tool_step(): one ReAct step, where the model may request tool calls

LangChainLLM talks to any OpenAI-compatible API (Gemini by default).
ScriptedLLM returns pre-written answers, so the whole agent can be tested
without a network or an API key.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from typing import Callable, TypeVar

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLM(ABC):
    def __init__(self) -> None:
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self._lock = threading.Lock()

    def _count(self, msg: AIMessage | None) -> None:
        with self._lock:
            self.calls += 1
            usage = getattr(msg, "usage_metadata", None) or {}
            self.input_tokens += usage.get("input_tokens", 0)
            self.output_tokens += usage.get("output_tokens", 0)

    @abstractmethod
    def structured(self, schema: type[T], system: str, user: str, tag: str) -> T: ...

    @abstractmethod
    def tool_step(self, messages: list[BaseMessage], tools: list, tag: str) -> AIMessage: ...

    def structured_from_messages(self, schema: type[T], messages: list[BaseMessage], instruction: str, tag: str) -> T:
        """Structured answer that also sees an earlier conversation (the ReAct transcript)."""
        transcript = "\n\n".join(_render(m) for m in messages)
        return self.structured(schema, instruction, transcript, tag)


def _render(m: BaseMessage) -> str:
    role = type(m).__name__.replace("Message", "").upper()
    text = m.content if isinstance(m.content, str) else str(m.content)
    calls = getattr(m, "tool_calls", None)
    if calls:
        text += "\n" + "\n".join(f"[tool call] {c['name']}({c['args']})" for c in calls)
    return f"### {role}\n{text}"


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # content blocks: keep the text parts
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


def flatten_tool_history(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Rewrite earlier tool calls and tool results as plain text turns.

    Some providers reject a replayed native tool call: Gemini 3 wants a hidden
    "thought signature" with each one, and the OpenAI-compatible client drops it
    (HTTP 400). Plain text keeps the same information and works with any
    provider. Consecutive user turns are merged into one.
    """
    out: list[BaseMessage] = []
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            calls = "\n".join(f"I called the tool {c['name']} with arguments {c['args']}." for c in m.tool_calls)
            text = (_text(m.content).strip() + "\n" + calls).strip()
            out.append(AIMessage(content=text))
        elif isinstance(m, ToolMessage):
            msg = HumanMessage(content=f"Result of tool {m.name}:\n{_text(m.content)}")
            if out and isinstance(out[-1], HumanMessage):
                out[-1] = HumanMessage(content=_text(out[-1].content) + "\n\n" + msg.content)
            else:
                out.append(msg)
        else:
            out.append(m)
    return out


class LangChainLLM(LLM):
    def __init__(self, model: str, base_url: str, api_key: str, temperature: float = 0.2):
        super().__init__()
        from langchain_openai import ChatOpenAI

        if not api_key:
            raise RuntimeError("LLM_API_KEY is not set. Put it in backend/.env (see .env.example).")
        self.chat = ChatOpenAI(
            model=model, base_url=base_url, api_key=api_key, temperature=temperature,
            max_retries=3, timeout=120,
        )

    def structured(self, schema: type[T], system: str, user: str, tag: str) -> T:
        runnable = self.chat.with_structured_output(schema, method="function_calling", include_raw=True)
        last_error: Exception | None = None
        for _ in range(3):  # the model occasionally returns invalid JSON: retry
            out = runnable.invoke([SystemMessage(system), HumanMessage(user)])
            self._count(out.get("raw"))
            if out.get("parsed") is not None:
                return out["parsed"]
            last_error = out.get("parsing_error")
        raise RuntimeError(f"[{tag}] model did not return valid {schema.__name__}: {last_error}")

    def tool_step(self, messages: list[BaseMessage], tools: list, tag: str) -> AIMessage:
        msg = self.chat.bind_tools(tools).invoke(flatten_tool_history(messages))
        self._count(msg)
        return msg


# A handler gets (tag, request) and returns the answer. For structured() the
# request is {"schema", "system", "user"}; for tool_step() it is {"messages"}.
Handler = Callable[[str, dict], object]


class ScriptedLLM(LLM):
    def __init__(self, handler: Handler):
        super().__init__()
        self.handler = handler
        self.log: list[str] = []

    def structured(self, schema: type[T], system: str, user: str, tag: str) -> T:
        self._count(None)
        self.log.append(tag)
        out = self.handler(tag, {"schema": schema, "system": system, "user": user})
        return out if isinstance(out, schema) else schema.model_validate(out)

    def tool_step(self, messages: list[BaseMessage], tools: list, tag: str) -> AIMessage:
        self._count(None)
        self.log.append(tag)
        out = self.handler(tag, {"messages": messages})
        return out if isinstance(out, AIMessage) else AIMessage(content=str(out))


def get_llm() -> LLM:
    from .config import settings

    return LangChainLLM(
        settings.llm_model, settings.llm_base_url, settings.llm_api_key, settings.llm_temperature
    )
