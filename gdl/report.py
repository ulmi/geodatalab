"""Workbench state as data, for scripts and coding agents (`--json` on the CLI).

Every field comes from the functions the TUI uses (`manage.state`, `Backend.url`,
`app_versions`, `own_choice`, `render.service_urls`, `Monitor.sample`, the journal), so the
JSON and the screens can't disagree. AGENTS.md documents the shapes.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time

from .backends import Backend, Container, backend_for
from .config import GdlError, Workbench, Settings, workbench_apps, workbench_bundles, own_choice
from .render import service_urls

MAX_OUTPUT = 1024 * 1024  # bytes of stdout / stderr kept per stream in exec --json


def summary(settings: Settings, inst: Workbench, be: Backend | None = None) -> dict:
    """One row of `gdl list`: what the workbench list in the TUI shows."""
    from .manage import state
    be = be or backend_for(settings, inst)
    st = state(settings, inst, be)
    url = None
    try:
        if inst.is_service or (st in ("running", "healthy", "starting") and inst.frontend != "none"):
            url = be.url() or None
    except GdlError:
        url = None
    return {"name": inst.name, "kind": inst.kind, "backend": inst.backend,
            "profile": None if inst.is_service else inst.profile,
            "template": inst.template if inst.is_service else None,
            "frontend": None if inst.is_service else inst.frontend,
            "state": st, "port": inst.port if inst.needs_port else None, "url": url,
            "workspace": inst.workspace or None}


def info(settings: Settings, inst: Workbench) -> dict:
    """`gdl info`: summary + what's in the workbench and where its files are."""
    from . import journal
    from .config import wants_linked_grass
    from .selfupdate import hint
    be = backend_for(settings, inst)
    d = summary(settings, inst, be)
    choice = own_choice(inst)
    d["packages"] = None if inst.is_service else {
        "bundles": workbench_bundles(inst),
        "extras": choice["extras"] if choice else [],
        "apps": {a["label"]: be.app_versions().get(a["label"]) for a in workbench_apps(inst)},
    }
    enforced = inst.backend == "container"
    d["data"] = [{"name": x.name, "path": x.path, "ro": x.ro, "ro_enforced": x.ro and enforced} for x in inst.data]
    d["services"] = {} if inst.is_service else service_urls(settings, internal=inst.backend == "container")
    if wants_linked_grass(inst):
        d["grass_from"] = inst.grass_from or None
    try:
        d["last_build"] = json.loads((inst.state_dir / "last-build.json").read_text())
    except (OSError, ValueError):
        d["last_build"] = None
    last = journal.entries(inst)[:1]
    d["last_change"] = {k: last[0][k] for k in ("when", "title")} if last else None
    d["update"] = hint(settings, inst.name) or None
    return d


def monitor(settings: Settings, inst: Workbench) -> dict:
    """`gdl monitor`: one Monitor sample (it measures CPU over its own short interval)."""
    from .monitor import Monitor
    s = Monitor().sample(backend_for(settings, inst))
    return {"running": s.running, "cpu_pct": round(s.cpu, 1), "cores": s.cores, "cpu_limit": s.cpu_limit,
            "mem_bytes": s.rss, "mem_limit": s.mem_limit, "processes": s.procs, "notebooks": s.kernels,
            "note": s.note or None}


def ro_warning(inst: Workbench) -> str | None:
    if inst.backend == "pixi" and any(d.ro for d in inst.data):
        return "read-only data folders are not enforced on pixi: the command could write to them"
    return None


def _kill_tree(pid: int) -> None:
    import psutil
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass


def _cmd(be: Backend, argv: list[str], timeout: float | None):
    if not argv:
        raise GdlError("Nothing to run. Usage: gdl -w NAME exec -- COMMAND [ARGS...]")
    if timeout and isinstance(be, Container):  # killing `podman exec` leaves the process running inside
        argv = ["timeout", str(math.ceil(timeout)), *argv]
    return be.exec_cmd(argv)


def exec_timeout(be: Backend, argv: list[str], timeout: float) -> int:
    """`gdl exec --timeout S`: like exec (output streams through), stopped after S seconds
    with exit code 124 (as coreutils timeout)."""
    cmd, env, cwd = _cmd(be, argv, timeout)
    try:
        p = subprocess.Popen(cmd, env=env, cwd=cwd)
    except FileNotFoundError as e:
        raise GdlError(f"Can't run {cmd[0]}: {e}") from None
    try:
        return p.wait(timeout=timeout + (5 if isinstance(be, Container) else 0))
    except subprocess.TimeoutExpired:
        _kill_tree(p.pid)
        p.wait()
        return 124


def exec_json(be: Backend, argv: list[str], timeout: float | None = None) -> dict:
    """`gdl exec --json`: run like exec, stdin passed through, and return the result as data."""
    cmd, env, cwd = _cmd(be, argv, timeout)
    started = time.monotonic()
    data = None
    try:  # a real stdin (terminal, pipe, file) goes straight through
        sys.stdin.fileno()
        stdin = sys.stdin
    except (AttributeError, OSError, ValueError):  # an in-memory one (tests, embedding): its text
        stdin, data = subprocess.PIPE, (sys.stdin.read() if sys.stdin else "").encode()
    try:
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError as e:
        raise GdlError(f"Can't run {cmd[0]}: {e}") from None
    timed_out = False
    try:
        out, err = p.communicate(input=data,
                                 timeout=None if timeout is None else timeout + (5 if isinstance(be, Container) else 0))
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(p.pid)
        out, err = p.communicate()
    code = 124 if timed_out else p.returncode
    if isinstance(be, Container) and timeout and code == 124:
        timed_out = True
    truncated = len(out) > MAX_OUTPUT or len(err) > MAX_OUTPUT
    result = {"exit_code": code, "stdout": out[:MAX_OUTPUT].decode(errors="replace"),
              "stderr": err[:MAX_OUTPUT].decode(errors="replace"),
              "seconds": round(time.monotonic() - started, 3), "timed_out": timed_out, "truncated": truncated,
              "warnings": [w] if (w := ro_warning(be.inst)) else []}
    return result


def dumps(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)
