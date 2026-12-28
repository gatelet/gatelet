## Start

[Gatelet](https://gatelet.github.io/) is a small Python web framework. It can run a chain of AI prompts, called an orchestration, and give it an API. For example, the first level works out what the person wants, the second answers, and the third checks the answer. You write the levels in one file, `prompt.py`.

```bash
pip install gatelet
gatelet new myapp
cd myapp
gatelet add ai
pip install "gatelet[claude]"
```

This creates `prompt.py` in your project folder and an API in `app/controllers/ai_controller.py`, and adds the settings to `.env`. Put your key there:

```ini
AI_PROVIDER=claude
ANTHROPIC_API_KEY=your-key
```

Run `gatelet run`, open `/docs` and try `POST /ai/{name}` with `assistant` as the name.

## Your prompts

Each dict in `prompt.py` is one orchestration, and each entry in it is a level:

```python
support = {
    "understand": "Say in one sentence what the customer needs.",
    "answer": "Write a friendly answer.",
    "check": {
        "prompt": "Correct any mistakes. Reply only with the final answer.",
        "provider": "openai",
    },
}
```

- To add a level, add an entry. To add an orchestration, add a dict. `support` above is at once available at `/ai/support`.
- Levels run from top to bottom. Each one reads the visitor's text and the answers of the levels above it. The last answer is the result.
- A level is a prompt, or a dict with `prompt` and, if you want, `provider` and `model`.
- A dict whose name starts with `_` is not an orchestration.
- `GET /ai` lists your orchestrations and their levels.

To use one in your own code:

```python
from gatelet import ai

reply = ai.run("support", "My order is late")
reply["answer"]                  # the last answer
reply["levels"]["understand"]    # the answer of one level
```

`ai.run()` raises `ai.AIError` when something in `.env` or `prompt.py` is wrong, or when a provider does not answer. Call it from a normal `def`. In `async def`, use `await asyncio.to_thread(ai.run, name, text)`.

## Providers

| `AI_PROVIDER` | Key | Model, unless you set another | Install |
|---|---|---|---|
| `claude` | `ANTHROPIC_API_KEY` | `claude-opus-5-6`, or `CLAUDE_MODEL` | `gatelet[claude]` |
| `openai` | `OPENAI_API_KEY` | `gpt-6.2-sol`, or `OPENAI_MODEL` | `gatelet[openai]` |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-flash`, or `DEEPSEEK_MODEL` | `gatelet[deepseek]` |

You can use several in one app: put each key in `.env`, and choose the provider in each level. Model names change, so check your provider's list.

Any other service with an OpenAI-style API works too. Choose a name and set its address and model. This one runs on your own computer with Ollama:

```ini
AI_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=your-model
```

Add `OLLAMA_API_KEY` if the service needs a key. Install `gatelet[openai]` for these.

## LangChain and LangGraph

`AI_ENGINE` chooses what runs the levels. Your prompts stay the same.

| `AI_ENGINE` | What it does | Install |
|---|---|---|
| `gatelet` (default) | Calls the provider's own package | see above |
| `langchain` | Calls the provider through LangChain | `gatelet[langchain]` |
| `langgraph` | Makes a LangGraph graph with one node for each level, and calls through LangChain | `gatelet[langgraph]` |

## Good to know

- **Each level is one paid call.** Before other people can open your app, use `app.post("/ai/{name}", login=True)` in `app/routes.py`. Otherwise anyone can spend your credit.
- The visitor's text is sent to the provider you choose. It is kept apart from your prompts, but a visitor can still try to talk the AI out of them, so do not put secrets in a prompt or trust an answer without a check.
- `AI_MAX_TOKENS` limits the length of each answer, and `AI_TIMEOUT` is the longest wait in seconds.
- Claude can decline a request for safety. With the `gatelet` engine, Claude then lets another Claude model try. `claude-opus-5-6` also needs an account that allows Anthropic to keep data for 30 days; otherwise set `CLAUDE_MODEL=claude-opus-5-5`.
- The providers were tested with a local stand-in server, not with real accounts yet. If something fails, please [open an issue](https://github.com/gatelet/gatelet/issues).
- Not built in yet: streaming, chat history, tools, and levels that run at the same time.
