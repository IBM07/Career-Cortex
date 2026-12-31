import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import llm  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own database, and none can reach a real model."""
    def no_model(*_a, **_k):
        raise ConnectionError("Ollama is off in tests")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(llm._client, "chat", no_model)
    monkeypatch.setattr(llm._probe, "list", no_model)


@pytest.fixture
def model(monkeypatch):
    """Pretend Ollama is running. Set model.answer to what it should say."""
    class Model:
        answer = "{}"
        calls = []

        def chat(self, **request):
            self.calls.append(request)
            return {"message": {"content": self.answer}}
    fake = Model()
    monkeypatch.setattr(llm, "status", lambda: (True, True))
    fake.calls = []
    monkeypatch.setattr(llm._client, "chat", fake.chat)
    return fake
