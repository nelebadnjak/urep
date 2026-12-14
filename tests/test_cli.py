from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from urep import __version__
from urep.cli import app

runner = CliRunner()


@pytest.mark.unit
def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert f"urep {__version__}" in result.output


@pytest.mark.unit
def test_id_with_prefix() -> None:
    result = runner.invoke(app, ["id", "--prefix", "BG"])
    assert result.exit_code == 0
    assert result.output.strip().startswith("bg-")


@pytest.mark.unit
def test_config_json_redacts_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UREP_TOKEN", "super-secret")
    monkeypatch.setenv("UREP_TAG", "nginx")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))
    result = runner.invoke(app, ["config", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["token"] == "****"
    assert data["tags"] == ["nginx"]
    assert "super-secret" not in result.output


@pytest.mark.unit
def test_pause_resume(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UREP_TOKEN", "secret")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))

    paused = runner.invoke(app, ["pause"])
    assert paused.exit_code == 0
    state_file = tmp_path / "state" / "state.json"
    assert json.loads(state_file.read_text())["paused"] is True

    resumed = runner.invoke(app, ["resume"])
    assert resumed.exit_code == 0
    assert json.loads(state_file.read_text())["paused"] is False


@pytest.mark.unit
def test_pause_direction(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UREP_TOKEN", "secret")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))
    result = runner.invoke(app, ["pause", "--in"])
    assert result.exit_code == 0
    data = json.loads((tmp_path / "state" / "state.json").read_text())
    assert data["paused_in"] is True
    assert data["paused_out"] is False
    assert data["paused"] is False

    resumed = runner.invoke(app, ["resume"])
    assert resumed.exit_code == 0
    data = json.loads((tmp_path / "state" / "state.json").read_text())
    assert data["paused_in"] is False
    assert data["paused_out"] is False


@pytest.mark.unit
def test_status_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UREP_TOKEN", "secret")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))
    result = runner.invoke(app, ["status", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["role"] == "peer"
    assert data["color"] == "GREEN"
    assert data["commits"] == 0


@pytest.mark.unit
def test_peers_reads_snapshot(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UREP_TOKEN", "secret")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path))
    (tmp_path / "peers.json").write_text(
        json.dumps(
            {
                "peers": [
                    {
                        "node_id": "node-x",
                        "role": "peer",
                        "tags": ["a"],
                        "address": "1.2.3.4:7801",
                        "last_seen": time.time(),
                    }
                ]
            }
        )
    )
    result = runner.invoke(app, ["peers"])
    assert result.exit_code == 0
    assert "node-x" in result.output
    assert "1.2.3.4:7801" in result.output


@pytest.mark.unit
def test_daemon_requires_token() -> None:
    result = runner.invoke(app, [])
    assert result.exit_code == 2
    assert "token is required" in result.output


@pytest.mark.unit
def test_daemon_flag_requires_token() -> None:
    result = runner.invoke(app, ["-d"])
    assert result.exit_code == 2
    assert "token is required" in result.output


@pytest.mark.unit
def test_daemon_flag_conflicts_with_subcommand() -> None:
    result = runner.invoke(app, ["-d", "version"])
    assert result.exit_code == 2
    assert "cannot be combined" in result.output


class _StubDaemon:
    def __init__(self, config: object) -> None:
        self.config = config
        self.ran = False

    def run(self) -> None:
        self.ran = True


def _patch_daemon(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[_StubDaemon]:
    created: list[_StubDaemon] = []

    def factory(config: object) -> _StubDaemon:
        instance = _StubDaemon(config)
        created.append(instance)
        return instance

    monkeypatch.setattr("urep.cli.Daemon", factory)
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))
    return created


@pytest.mark.unit
def test_daemon_flag_uses_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    created = _patch_daemon(monkeypatch, tmp_path)
    result = runner.invoke(app, ["-d", "--token", "123"])
    assert result.exit_code == 0, result.output
    assert created and created[0].ran
    assert created[0].config.token.get_secret_value() == "123"  # type: ignore[attr-defined]


@pytest.mark.unit
def test_daemon_subcommand_uses_global_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    created = _patch_daemon(monkeypatch, tmp_path)
    result = runner.invoke(app, ["--token", "123", "daemon"])
    assert result.exit_code == 0, result.output
    assert created and created[0].ran
    assert created[0].config.token.get_secret_value() == "123"  # type: ignore[attr-defined]
