"""`make graph-v2` raises Neo4j memory for the rebuild only and always restores the serving sizes.

The recipe is exercised for real (GNU make + sh) against a fake `docker` on PATH that logs every
call together with the Neo4j memory env it saw, so no container is started. Behaviour under test
(docs/infrastructure/local_dev.md "Neo4j memory"):

- the neo4j recreate and the ingestion run both see the rebuild sizes (a `compose run` recreates
  neo4j from the env it sees, so the two must agree);
- the serving sizes come back afterwards, after a failed rebuild too, and the failure status is
  the rebuild's (make reports it as `Error <n>`);
- `GRAPH_ARGS=--report` does not touch Neo4j memory.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

FAKE_DOCKER = """#!/bin/sh
echo "$* | heap=${NEO4J_HEAP_MAX-unset} tx=${NEO4J_TX_MEMORY_MAX-unset}" >> "$FAKE_DOCKER_LOG"
case "$*" in
  *" run "*) [ -n "$FAKE_RUN_FAIL" ] && exit 7 ;;
  *"up -d"*) [ -n "$FAKE_UP_FAIL" ] && exit 9 ;;
esac
exit 0
"""

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="GNU make not installed")


def _make(
    tmp_path: Path, *args: str, target: str = "graph-v2", **env: str
) -> tuple[subprocess.CompletedProcess, list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "docker.log"
    log.write_text("")
    full_env = {k: v for k, v in os.environ.items() if not k.startswith(("NEO4J_", "GRAPH_"))}
    full_env.update(LC_ALL="C", PATH=f"{bin_dir}{os.pathsep}{full_env['PATH']}", FAKE_DOCKER_LOG=str(log), **env)
    make_args = list(args)
    if make_args and not make_args[0].startswith("-") and "=" not in make_args[0] and target == "graph-v2":
        target = make_args.pop(0)
    proc = subprocess.run(
        ["make", "-C", str(REPO_ROOT), target, *make_args],
        env=full_env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return proc, log.read_text().splitlines()


def test_rebuild_runs_at_rebuild_sizes_then_restores_serving_sizes(tmp_path):
    proc, calls = _make(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert len(calls) == 3, calls
    recreate, run, restore = calls
    assert recreate.startswith("compose up -d --no-deps --wait neo4j")
    assert recreate.endswith("| heap=5g tx=4000m")
    assert " run --rm ingestion python -m pipelines.v2_graph_loader" in run
    assert run.endswith("| heap=5g tx=4000m")
    # restore: same command, original env (nothing exported -> compose falls back to its defaults)
    assert restore == "compose up -d --no-deps --wait neo4j | heap=unset tx=unset"


def test_failed_rebuild_still_restores_serving_sizes_and_keeps_exit_code(tmp_path):
    proc, calls = _make(tmp_path, FAKE_RUN_FAIL="1")
    assert proc.returncode != 0
    assert "Error 7" in proc.stderr  # make reports the rebuild's own exit status
    assert calls[-1] == "compose up -d --no-deps --wait neo4j | heap=unset tx=unset"
    assert any(" run --rm ingestion" in c and c.endswith("heap=5g tx=4000m") for c in calls)


def test_failed_recreate_skips_the_run_and_still_restores(tmp_path):
    proc, calls = _make(tmp_path, FAKE_UP_FAIL="1")
    assert proc.returncode != 0
    assert "Error 9" in proc.stderr
    assert not any(" run " in c for c in calls)
    assert calls[-1].startswith("compose up -d --no-deps --wait neo4j")


def test_rebuild_sizes_are_overridable(tmp_path):
    proc, calls = _make(tmp_path, "GRAPH_HEAP_MAX=6g", "GRAPH_TX_MEMORY_MAX=4800m")
    assert proc.returncode == 0, proc.stderr
    assert calls[0].endswith("| heap=6g tx=4800m")
    assert calls[1].endswith("| heap=6g tx=4800m")
    assert calls[2].endswith("| heap=unset tx=unset")


def test_restore_uses_the_callers_own_serving_override(tmp_path):
    proc, calls = _make(tmp_path, NEO4J_HEAP_MAX="2g", NEO4J_TX_MEMORY_MAX="1500m")
    assert proc.returncode == 0, proc.stderr
    assert calls[0].endswith("| heap=5g tx=4000m")
    assert calls[-1].endswith("| heap=2g tx=1500m")


def test_report_does_not_resize_neo4j(tmp_path):
    proc, calls = _make(tmp_path, "GRAPH_ARGS=--report")
    assert proc.returncode == 0, proc.stderr
    assert len(calls) == 1, calls
    assert " run --rm ingestion" in calls[0] and "--report" in calls[0]
    assert calls[0].endswith("| heap=unset tx=unset")


def test_data_v2_graph_step_is_the_resizing_target(tmp_path):
    proc, calls = _make(tmp_path, "data-v2")
    assert proc.returncode == 0, proc.stderr
    assert len(calls) == 8, calls
    assert all(c.endswith("| heap=unset tx=unset") for c in calls[:5])
    recreate, run, restore = calls[-3:]
    assert recreate.startswith("compose up -d --no-deps --wait neo4j")
    assert recreate.endswith("| heap=5g tx=4000m")
    assert " run --rm ingestion python -m pipelines.v2_graph_loader" in run
    assert run.endswith("| heap=5g tx=4000m")
    assert restore == "compose up -d --no-deps --wait neo4j | heap=unset tx=unset"
