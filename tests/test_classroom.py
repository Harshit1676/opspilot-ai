"""Classroom launcher state transitions without Windows processes or Docker."""

from pathlib import Path
from subprocess import TimeoutExpired
from types import ModuleType
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def launcher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    import classroom

    monkeypatch.setattr(classroom, "HOME", tmp_path)
    return classroom


def gateways() -> dict[str, dict]:
    return {name: {"State": "running", "Publishers": [{
        "URL": "127.0.0.1", "Protocol": "tcp", "PublishedPort": port, "TargetPort": port,
    }]} for name, port in (("diagnostics", 8001), ("recovery", 8002))}


@pytest.mark.parametrize("occupied", [8000, 8001, 8002])
def test_bind_conflict_precedes_compose_up(launcher: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                          occupied: int) -> None:
    def bind(address: tuple[str, int]) -> None:
        if address == ("127.0.0.1", occupied):
            raise OSError("address already in use")

    socket = MagicMock()
    socket.return_value.__enter__.return_value.bind.side_effect = bind
    monkeypatch.setattr(launcher.socket, "socket", socket)
    monkeypatch.setattr(launcher, "running", lambda: False)
    monkeypatch.setattr(launcher, "containers", dict)
    compose = MagicMock()
    monkeypatch.setattr(launcher, "compose", compose)
    with pytest.raises(RuntimeError, match=str(occupied)):
        launcher.start_services()
    compose.assert_not_called()


def test_duplicate_start_reuses_owned_bindings(launcher: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "running", lambda: True)
    monkeypatch.setattr(launcher, "containers", gateways)
    monkeypatch.setattr(launcher, "counts", lambda: "(0, 0, 0)")
    monkeypatch.setattr(launcher, "dashboard", lambda: None)
    monkeypatch.setattr(launcher, "wait_for", lambda *args: None)
    pair = MagicMock()
    monkeypatch.setattr(launcher, "pair", pair)
    monkeypatch.setattr(launcher.os, "startfile", lambda url: None, raising=False)
    compose, spawn = MagicMock(), MagicMock()
    monkeypatch.setattr(launcher, "compose", compose)
    monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
    launcher.start_services()
    pair.assert_called_once()
    compose.assert_not_called()
    spawn.assert_not_called()


@pytest.mark.parametrize("field,value", [("URL", "0.0.0.0"), ("TargetPort", 9999), ("Protocol", "udp")])
def test_project_binding_must_match(launcher: ModuleType, field: str, value: str | int) -> None:
    rows = gateways()
    rows["diagnostics"]["Publishers"][0][field] = value
    assert not launcher.owns_binding(rows["diagnostics"], 8001)


def test_partial_start_rolls_back_only_changed_services(launcher: ModuleType,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    before = {"order-service": {"State": "running"}, "diagnostics": {"State": "exited"}}
    after = {**before, **gateways()}
    monkeypatch.setattr(launcher, "running", lambda: False)
    monkeypatch.setattr(launcher, "check_bindings", lambda *args: None)
    monkeypatch.setattr(launcher, "containers", MagicMock(side_effect=[before, after]))
    calls = []

    def compose(*args: str) -> str:
        calls.append(args)
        if args[0] == "up":
            raise RuntimeError("partial startup")
        return ""

    monkeypatch.setattr(launcher, "compose", compose)
    with pytest.raises(RuntimeError, match="partial startup"):
        launcher.start_services()
    assert calls[1:] == [("stop", "diagnostics", "recovery"), ("rm", "-f", "recovery")]


@pytest.mark.parametrize("slow_exit", [False, True])
def test_failed_readiness_waits_for_its_child_before_cleanup(
    launcher: ModuleType, monkeypatch: pytest.MonkeyPatch, slow_exit: bool,
) -> None:
    marker = launcher.HOME / "stop.request"
    monkeypatch.setattr(launcher, "running", lambda: False)
    monkeypatch.setattr(launcher, "containers", MagicMock(side_effect=[{}, gateways()]))
    monkeypatch.setattr(launcher, "check_bindings", lambda *args: None)
    monkeypatch.setattr(launcher, "counts", lambda: "(1, 0, 0)")
    monkeypatch.setattr(launcher, "wait_for", MagicMock(side_effect=["unhealthy", RuntimeError("readiness")]))
    compose = MagicMock()
    monkeypatch.setattr(launcher, "compose", compose)
    child = MagicMock()
    child.poll.return_value = None

    def wait(timeout: int) -> int:
        assert marker.exists() and compose.call_count == 1
        if slow_exit:
            raise TimeoutExpired("classroom", timeout)
        return 0

    child.wait.side_effect = wait
    monkeypatch.setattr(launcher.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *args, **kwargs: child)
    with pytest.raises(TimeoutExpired if slow_exit else RuntimeError):
        launcher.start_services()
    child.wait.assert_called_once_with(timeout=30)
    assert marker.exists() == slow_exit
    assert [call.args[0] for call in compose.call_args_list] == (["up"] if slow_exit else ["up", "down"])


def test_timed_out_stop_retry_and_restart(launcher: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    marker = launcher.HOME / "stop.request"
    monkeypatch.setattr(launcher, "running", lambda: True)
    monkeypatch.setattr(launcher.time, "sleep", lambda _: None)
    compose = MagicMock()
    monkeypatch.setattr(launcher, "compose", compose)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="still draining"):
            launcher.stop_server()
        assert marker.exists()
    with pytest.raises(RuntimeError, match="stopping"):
        launcher.start_services()
    compose.assert_not_called()
    # The previous process exited without cleaning its marker. A fresh start
    # must clear it before admitting the next process.
    monkeypatch.setattr(launcher, "running", lambda: False)
    monkeypatch.setattr(launcher, "containers", dict)
    monkeypatch.setattr(launcher, "check_bindings", MagicMock(side_effect=RuntimeError("preflight")))
    with pytest.raises(RuntimeError, match="preflight"):
        launcher.start_services()
    assert not marker.exists()
    launcher.stop_server()
    launcher.stop_server()


def test_ordinary_stop_waits_for_backend_exit(launcher: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "running", MagicMock(side_effect=[True, True, False]))
    marker = launcher.HOME / "stop.request"
    observed = []
    monkeypatch.setattr(launcher.time, "sleep", lambda _: observed.append(marker.exists()))
    launcher.stop_server()
    assert observed == [True] and not marker.exists()
