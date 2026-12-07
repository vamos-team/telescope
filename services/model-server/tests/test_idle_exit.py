import asyncio
import signal
import time
from types import SimpleNamespace

import main


def _app(working: int, idle_for: float):
    return SimpleNamespace(state=SimpleNamespace(working=working, last_work=time.monotonic() - idle_for))


def test_idle_exit_sends_sigterm_when_idle(monkeypatch):
    sent = []
    monkeypatch.setattr(main.os, "kill", lambda pid, sig: sent.append(sig))
    asyncio.run(asyncio.wait_for(main._watch_idle(_app(0, 5), 1), timeout=5))
    assert sent == [signal.SIGTERM]


def test_idle_exit_waits_while_request_in_flight(monkeypatch):
    sent = []
    monkeypatch.setattr(main.os, "kill", lambda pid, sig: sent.append(sig))
    try:
        asyncio.run(asyncio.wait_for(main._watch_idle(_app(1, 5), 1), timeout=2))
    except asyncio.TimeoutError:
        pass
    assert sent == []


def test_idle_seconds_from_env(monkeypatch):
    monkeypatch.delenv(main.IDLE_ENV, raising=False)
    assert main.idle_seconds_from_env() == 0
    monkeypatch.setenv(main.IDLE_ENV, "900")
    assert main.idle_seconds_from_env() == 900
    monkeypatch.setenv(main.IDLE_ENV, "abc")
    assert main.idle_seconds_from_env() == 0


def test_work_marks_last_activity(api):
    app = api.app
    app.state.last_work = 0
    api.post("/embed", json={"model": "m", "texts": ["a"]})
    assert app.state.last_work > 0 and app.state.working == 0
