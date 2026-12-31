"""The only place that talks to Ollama."""
import json
import logging

import httpx
import ollama

import config

log = logging.getLogger(__name__)


# Ollama's default context can be 4k tokens, and it drops whatever doesn't fit without saying so.
CONTEXT_TOKENS = 8192
ANSWER_TOKENS = 1024
MAX_CHARS = 20_000  # Roughly 5,000 to 6,000 tokens, which leaves room for the prompt and the answer.

# A running server accepts at once. Without a short limit, Windows waits seconds when nothing is listening.
_probe = ollama.Client(timeout=httpx.Timeout(3, connect=0.4))
# Loading a large model and reading on a slow computer can take minutes.
_client = ollama.Client(timeout=httpx.Timeout(300, connect=2))


def status():
    """(running, model installed)"""
    try:
        names = {m.model for m in _probe.list().models}
    except Exception as err:  # The client raises several unrelated types when the server is down.
        log.debug("Ollama unavailable: %s", err)
        return False, False
    return True, bool(names & {config.OLLAMA_MODEL, f"{config.OLLAMA_MODEL}:latest"})


def ask(prompt, text, schema):
    """The model's answer as an object that follows `schema`, or None if there was no usable answer."""
    try:
        response = _client.chat(
            model=config.OLLAMA_MODEL,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text[:MAX_CHARS]}],
            options={"temperature": 0.0, "num_ctx": CONTEXT_TOKENS, "num_predict": ANSWER_TOKENS},
            format=schema,
            think=False,  # Reasoning models would otherwise spend the whole answer thinking.
        )
        data = json.loads(response["message"]["content"])
    except Exception as err:  # Callers carry on without the model.
        log.warning("No usable answer from Ollama: %s", err)
        return None
    return data if isinstance(data, dict) else None
