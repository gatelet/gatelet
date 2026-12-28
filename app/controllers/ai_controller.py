"""Runs the orchestrations in prompt.py."""
from gatelet import ai


def index():
    """List the orchestrations and their levels."""
    try:
        return {name: list(levels) for name, levels in ai.orchestrations().items()}
    except ai.AIError as error:
        return {"error": str(error)}


def run(name: str, text: str):
    """Run one orchestration on the text."""
    try:
        return ai.run(name, text)
    except ai.AIError as error:
        return {"error": str(error)}
