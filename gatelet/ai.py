"""AI orchestration: run the levels in prompt.py with the provider set in .env.

The provider packages are optional and loaded only when used.
"""
import importlib
import os
import re
import runpy
from functools import lru_cache
from pathlib import Path
from typing import TypedDict

from .logs import logger

PROMPT_FILE = "prompt.py"
ENGINES = ("gatelet", "langchain", "langgraph")
LEVEL_KEYS = {"prompt", "provider", "model"}

# name: (setting with the key, model, address)
PROVIDERS = {
    "claude": ("ANTHROPIC_API_KEY", "claude-opus-5-6", None),
    "openai": ("OPENAI_API_KEY", "gpt-6.2-sol", None),
    "deepseek": ("DEEPSEEK_API_KEY", "deepseek-flash", "https://api.deepseek.com"),
}

# When these models decline a request, Claude can let another of its models answer it
WITH_FALLBACK = ("claude-opus-5", "claude-sonnet-5-", "claude-fable-5-")

REASONS = {
    400: "the request was refused as not valid. Check the model name",
    401: "the API key is wrong",
    403: "this API key may not use the model",
    404: "the model was not found",
    429: "too many requests, or no credit left",
}


class AIError(Exception):
    """Something to fix in .env or prompt.py, or a provider that did not answer."""


# prompt.py

_loaded = (None, {})  # (version of the file, its orchestrations)


def orchestrations():
    """Every orchestration in prompt.py. A changed file is read again."""
    global _loaded
    file = Path(PROMPT_FILE).resolve()
    if not file.is_file():
        raise AIError("There is no prompt.py in this folder. Create it with: gatelet add ai")
    info = file.stat()
    version = (file, info.st_mtime_ns, info.st_size)
    if _loaded[0] != version:
        _loaded = (version, read_prompts(file))
    return _loaded[1]


def read_prompts(file):
    """Each dict in the file is an orchestration, unless its name starts with _"""
    try:
        values = runpy.run_path(str(file))
    except SyntaxError as error:
        raise AIError(f"prompt.py line {error.lineno}: {error.msg}") from error
    except Exception as error:
        raise AIError(f"prompt.py: {type(error).__name__}: {error}") from error
    return {
        name: check_levels(name, value)
        for name, value in values.items()
        if isinstance(value, dict) and not name.startswith("_")
    }


def check_levels(name, levels):
    """Return {level: settings}, and explain a mistake in the user's words."""
    if not levels:
        raise AIError(f"prompt.py: {name} has no levels")
    checked = {}
    for level, settings in levels.items():
        place = f"prompt.py: {name}, level {level!r}"
        if isinstance(settings, str):
            settings = {"prompt": settings}
        if not isinstance(level, str) or not isinstance(settings, dict):
            raise AIError(f'{place}: write "level name": "prompt"')
        unknown = set(settings) - LEVEL_KEYS
        if unknown:
            raise AIError(f"{place}: unknown setting {', '.join(sorted(map(str, unknown)))}. "
                          "Use prompt, provider or model")
        if not all(isinstance(value, str) for value in settings.values()):
            raise AIError(f"{place}: prompt, provider and model must be text")
        if not settings.get("prompt", "").strip():
            raise AIError(f"{place}: the prompt is empty")
        checked[level] = settings
    return checked


# Settings

def number(name, value):
    try:
        return int(value)
    except ValueError:
        raise AIError(f"{name} in .env must be a whole number") from None


def settings_for(level):
    """Return (provider, model, key, address). The level wins over .env."""
    provider = (level.get("provider") or os.getenv("AI_PROVIDER") or "claude").strip().lower()
    if not re.fullmatch("[a-z][a-z0-9_]*", provider):
        raise AIError(f"The provider name {provider!r} is not valid")
    prefix = provider.upper()
    key_name, model, address = PROVIDERS.get(provider, (f"{prefix}_API_KEY", None, None))
    model = level.get("model") or os.getenv(f"{prefix}_MODEL") or model
    address = os.getenv(f"{prefix}_BASE_URL") or address
    key = os.getenv(key_name)
    if provider not in PROVIDERS:  # any service with an OpenAI-style API
        if not address or not model:
            raise AIError(f"Unknown provider {provider}. Use {', '.join(PROVIDERS)}, or set "
                          f"{prefix}_BASE_URL and {prefix}_MODEL in .env")
        key = key or "none"  # a model on your own computer needs no key
    if not key:
        raise AIError(f"Set {key_name} in .env to use {provider}")
    return provider, model, key, address


# Asking a model

@lru_cache(maxsize=20)
def claude_client(key, address, timeout):
    options = {"base_url": address} if address else {}
    return importlib.import_module("anthropic").Anthropic(api_key=key, timeout=timeout, **options)


@lru_cache(maxsize=20)
def openai_client(key, address, timeout):
    options = {"base_url": address} if address else {}
    return importlib.import_module("openai").OpenAI(api_key=key, timeout=timeout, **options)


@lru_cache(maxsize=20)
def langchain_model(provider, model, key, address, max_tokens, timeout):
    kind = {"claude": "anthropic", "deepseek": "deepseek"}.get(provider, "openai")
    options = {"base_url": address} if address else {}
    return importlib.import_module("langchain.chat_models").init_chat_model(
        model, model_provider=kind, api_key=key, max_tokens=max_tokens, timeout=timeout, **options
    )


# Each function returns (answer, why it stopped)

def ask_claude(model, key, address, prompt, text, max_tokens, timeout):
    options = {}
    if model.startswith(WITH_FALLBACK):
        options = {
            "extra_headers": {"anthropic-beta": "server-side-fallback-2026-07-01"},
            "extra_body": {"fallbacks": "default"},
        }
    reply = claude_client(key, address, timeout).beta.messages.create(
        model=model, max_tokens=max_tokens, system=prompt,
        messages=[{"role": "user", "content": text}], **options,
    )
    answer = "".join(block.text for block in reply.content if block.type == "text")
    return answer, reply.stop_reason


def ask_openai(model, key, address, prompt, text, max_tokens, timeout):
    reply = openai_client(key, address, timeout).responses.create(
        model=model, instructions=prompt, input=text, max_output_tokens=max_tokens, store=False,
    )
    return reply.output_text, reply.incomplete_details and reply.incomplete_details.reason


def ask_compatible(model, key, address, prompt, text, max_tokens, timeout):
    """DeepSeek, and other services with an OpenAI-style API."""
    reply = openai_client(key, address, timeout).chat.completions.create(
        model=model, max_tokens=max_tokens,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
    )
    return reply.choices[0].message.content, reply.choices[0].finish_reason


def ask_langchain(provider, model, key, address, prompt, text, max_tokens, timeout):
    chat = langchain_model(provider, model, key, address, max_tokens, timeout)
    reply = chat.invoke([("system", prompt), ("human", text)])
    content = reply.content
    if not isinstance(content, str):
        content = "".join(
            part if isinstance(part, str) else part.get("text", "")
            for part in content if isinstance(part, str) or part.get("type") == "text"
        )
    info = reply.response_metadata
    reason = info.get("stop_reason") or info.get("finish_reason")
    return content, reason or (info.get("incomplete_details") or {}).get("reason")


def ask(level, text, engine):
    """Send one level to its provider and return the answer."""
    provider, model, key, address = settings_for(level)
    max_tokens = number("AI_MAX_TOKENS", os.getenv("AI_MAX_TOKENS") or 16000)
    timeout = number("AI_TIMEOUT", os.getenv("AI_TIMEOUT") or 300)
    details = (model, key, address, level["prompt"], text, max_tokens, timeout)
    try:
        if engine != "gatelet":
            answer, reason = ask_langchain(provider, *details)
        else:
            call = {"claude": ask_claude, "openai": ask_openai}.get(provider, ask_compatible)
            answer, reason = call(*details)
    except ImportError as error:
        extra = engine if engine != "gatelet" else provider if provider in PROVIDERS else "openai"
        raise AIError(f'Run: pip install "gatelet[{extra}]"') from error
    except Exception as error:
        logger.exception("%s did not answer", provider)
        why = REASONS.get(getattr(error, "status_code", None), type(error).__name__)
        raise AIError(f"{provider} did not answer: {why}") from error

    if reason in ("refusal", "content_filter"):
        raise AIError(f"{provider} declined to answer this")
    cut_off = reason in ("max_tokens", "max_output_tokens", "length")
    if not (answer or "").strip():
        raise AIError(f"{provider} sent an empty answer"
                      + (". Raise AI_MAX_TOKENS in .env" if cut_off else ""))
    if cut_off:
        logger.warning("The answer from %s was cut off. Raise AI_MAX_TOKENS in .env", provider)
    return answer.strip()


# Running the levels

def message_for(text, results):
    """What a level reads. The visitor's text never becomes part of your prompt."""
    if not results:
        return text
    done = "\n".join(f'<level name="{name}">\n{answer}\n</level>'
                     for name, answer in results.items())
    return f"<request>\n{text}\n</request>\n\nResults of the earlier levels:\n{done}"


class State(TypedDict):
    text: str
    results: dict


def run_graph(levels, text):
    """The same levels as a LangGraph graph, with one node for each level."""
    try:
        graphs = importlib.import_module("langgraph.graph")
    except ImportError as error:
        raise AIError('Run: pip install "gatelet[langgraph]"') from error

    def node(name, level):
        def step(state: State):
            answer = ask(level, message_for(state["text"], state["results"]), "langgraph")
            return {"results": {**state["results"], name: answer}}
        return step

    graph = graphs.StateGraph(State)
    before = graphs.START
    for index, (name, level) in enumerate(levels.items(), 1):
        node_name = f"{index} " + re.sub(r"\W", "_", name)  # some signs are not allowed
        graph.add_node(node_name, node(name, level))
        graph.add_edge(before, node_name)
        before = node_name
    graph.add_edge(before, graphs.END)
    limit = {"recursion_limit": len(levels) + 5}
    return graph.compile().invoke({"text": text, "results": {}}, limit)["results"]


def run(name, text):
    """Run every level of one orchestration, in order.

    Returns {"answer": the last answer, "levels": {level: answer}}.
    """
    found = orchestrations()
    if name not in found:
        raise AIError(f"There is no {name!r} in prompt.py. It has: {', '.join(found) or 'none'}")
    if not text.strip():
        raise AIError("The text is empty")
    engine = (os.getenv("AI_ENGINE") or "gatelet").strip().lower()
    if engine not in ENGINES:
        raise AIError(f"AI_ENGINE in .env must be {', '.join(ENGINES)}")

    levels = found[name]
    if engine == "langgraph":
        results = run_graph(levels, text)
    else:
        results = {}
        for level_name, level in levels.items():
            results[level_name] = ask(level, message_for(text, results), engine)
    return {"answer": list(results.values())[-1], "levels": results}
