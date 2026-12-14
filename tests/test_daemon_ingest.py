from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from urep.config import Config
from urep.daemon import Daemon
from urep.gitrepo import blob_hash
from urep.hlc import HLC
from urep.paths import mirror_rel


def _daemon(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str = "cluster"
) -> tuple[Daemon, Path]:
    root = tmp_path / "allowed"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("UREP_TOKEN", "test-token")
    monkeypatch.setenv("UREP_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("UREP_ACCEPT_ROOTS", str(root))
    monkeypatch.setenv("UREP_TAG", "test")
    monkeypatch.setenv("UREP_STARTUP_INGEST", mode)
    path = root / "app.yaml"
    monkeypatch.setenv("UREP_PATH", str(path))
    return Daemon(Config.load()), path


def _remote(path: Path, data: bytes, version: HLC) -> dict:
    return {
        "path": str(path),
        "version": str(version),
        "blob": blob_hash(data),
        "mode": "0644",
        "tags": ["test"],
        "hp": [],
        "ho": [],
        "data": data,
        "msg_id": f"msg-{version}",
        "node_id": "peer",
    }


def test_ingest_cluster_mode_snapshots_and_marks_prejoin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "cluster")
    path.write_text("local\n")
    daemon._ingest_existing()
    rel = mirror_rel(path)
    assert rel in daemon.state
    assert rel in daemon._prejoin
    assert daemon.state[rel].blob == blob_hash(b"local\n")


def test_ingest_off_mode_does_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "off")
    path.write_text("local\n")
    daemon._ingest_existing()
    assert daemon.state == {}
    assert daemon._prejoin == set()


def test_ingest_skips_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "cluster")
    daemon._ingest_existing()
    assert daemon.state == {}


def test_ingest_mtime_mode_uses_file_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "mtime")
    path.write_text("local\n")
    old = time.time() - 3600
    os.utime(path, (old, old))
    daemon._ingest_existing()
    rel = mirror_rel(path)
    assert rel in daemon.state
    assert rel not in daemon._prejoin
    assert abs(daemon.state[rel].version.wall_ms - int(old * 1000)) <= 5


def test_prejoin_lets_older_remote_win(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "cluster")
    path.write_text("local\n")
    daemon._ingest_existing()
    rel = mirror_rel(path)
    older = HLC(daemon.state[rel].version.wall_ms - 1000, 0, "peer")
    ok, reason = daemon._apply_remote(_remote(path, b"remote\n", older), "peer")
    assert ok and reason == "ok"
    assert path.read_bytes() == b"remote\n"
    assert rel not in daemon._prejoin


def test_mtime_mode_older_remote_is_noop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    daemon, path = _daemon(monkeypatch, tmp_path, "mtime")
    path.write_text("local\n")
    daemon._ingest_existing()
    rel = mirror_rel(path)
    older = HLC(daemon.state[rel].version.wall_ms - 1000, 0, "peer")
    ok, reason = daemon._apply_remote(_remote(path, b"remote\n", older), "peer")
    assert ok and reason == "noop"
    assert path.read_bytes() == b"local\n"
