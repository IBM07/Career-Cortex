"""The only place that talks to Ollama."""
import json
import logging

import httpx
import ollama

import config

log = logging.getLogger(__name__)


# A running server accepts at once. Without a short limit, Windows waits seconds when nothing is listening.
_probe = ollama.Client(timeout=httpx.Timeout(3, connect=0.4))


def status():
    """(running, model installed)"""
    try:
        names = {m.model for m in _probe.list().models}
    except Exception as err:  # The client raises several unrelated types when the server is down.
        log.debug("Ollama unavailable: %s", err)
        return False, False
    return True, bool(names & {config.OLLAMA_MODEL, f"{config.OLLAMA_MODEL}:latest"})


def ask(prompt, text):
    """The model's JSON object, or None if there was no usable answer."""
    try:
        response = ollama.chat(
            model=config.OLLAMA_MODEL,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
            options={"temperature": 0.0},
            format="json",
        )
        data = json.loads(response["message"]["content"])
    except Exception as err:  # Callers carry on without the model.
        log.warning("No usable answer from Ollama: %s", err)
        return None
    return data if isinstance(data, dict) else None
