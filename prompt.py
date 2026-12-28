"""Your AI prompts. Edit them, or add your own: nothing else needs to change.

Each dict below is one orchestration, and its name is the name you call.
Each entry in it is a level. Levels run from top to bottom, and each one reads the
visitor's text and the answers of the levels above it. The last answer is the result.

A level is a prompt, or a dict that also chooses who answers:

    "check": {
        "prompt": "Find mistakes.",
        "provider": "openai",       # claude, openai or deepseek
        "model": "gpt-6.2-sol",
    },

Without them, the level uses AI_PROVIDER from .env.
A name that starts with _ is not an orchestration.
"""

assistant = {
    "understand": "Say in one or two sentences what the person wants. Do not answer it yet.",
    "answer": "Answer the request. Be correct, clear and short.",
    "review": (
        "Check the earlier answer for mistakes and missing parts. "
        "Reply only with the final, corrected answer."
    ),
}

summary = {
    "summarize": "Summarize the text in at most three short sentences.",
}
