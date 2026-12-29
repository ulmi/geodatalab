"""Rename and duplicate workbenches (not services: a service's data volume is named
after it, so services are only ever created and deleted), and what quitting the
manager stops."""
from __future__ import annotations

import shutil
import subprocess

from .backends import Container, Out, Pixi, backend_for, workbench_tag
from .config import FRONTENDS, WORKBENCH_RE, GdlError, Workbench, Settings, app_only, workbench_apps


def shell_only(inst: Workbench) -> bool:
    """A pixi workbench without front end or GUI app: no process of its own, just the env
    (shell, gdl exec). A container one still runs (sleep infinity) for its shell."""
    return (inst.backend == "pixi" and not inst.is_service and inst.frontend == "none"
            and not workbench_apps(inst))


def remember_build(inst: Workbench, what: str, seconds: float) -> None:
    """Overview's "Last build" line (and `gdl info`): what ran, when, how long."""
    import json
    from datetime import datetime
    inst.state_dir.mkdir(parents=True, exist_ok=True)
    (inst.state_dir / "last-build.json").write_text(json.dumps(
        {"when": datetime.now().isoformat(timespec="seconds"), "what": what, "seconds": round(seconds)}))


def state(settings: Settings, inst: Workbench, be=None) -> str:
    """The word the workbench list shows: running / healthy / starting / stopped / app open,
    open / closed (GUI app workbenches), ready / not built (shell-only pixi workbenches)."""
    be = be or backend_for(settings, inst)
    if not inst.is_service and inst.frontend == "none" and workbench_apps(inst):  # a GUI app workbench
        return "open" if be.apps_running() else "closed"
    running = be.is_running()
    if shell_only(inst) and not running:  # nothing of its own runs: is the env there?
        return "ready" if be.installed() else "not built"
    return (be.health() or "running") if running else ("app open" if be.apps_running() else "stopped")


def _check_name(settings: Settings, new: str) -> None:
    if not WORKBENCH_RE.match(new):
        raise GdlError("Workbench names: lowercase letters, digits and '-' (up to 31).")
    if new == "default":
        raise GdlError("'default' is the workbench the others inherit from: pick another name.")
    if new in settings.names():
        raise GdlError(f"Workbench '{new}' already exists.")


def _retag(settings: Settings, src, dst, move: bool) -> bool:
    """A container workbench on its own image tag: give `dst` its own tag of that image
    (and drop the old one when moving). False = nothing to do, or the image is missing."""
    if src.backend != "container" or src.image_tag != workbench_tag(src):
        return False
    rt = Container(settings, src).rt
    old, new = f"geodatalab:{workbench_tag(src)}", f"geodatalab:{workbench_tag(dst)}"
    if subprocess.run([rt, "tag", old, new], capture_output=True).returncode:
        return False
    if move:
        subprocess.run([rt, "rmi", old], capture_output=True)
    settings.update(settings.get(dst.name), image_tag=workbench_tag(dst))
    return True


def _workbench(settings: Settings, name: str, what: str):
    inst = settings.get(name)
    if inst.is_service:
        raise GdlError(f"Services can't be {what}: their data volume is named after them. "
                       "Create a new one with New workbench.")
    return inst


def rename(settings: Settings, old: str, new: str, out: Out) -> bool:
    """Rename a stopped workbench. True = its own pixi env has to be built again
    (an installed env can't move: its files hold their own path)."""
    _check_name(settings, new)
    inst = _workbench(settings, old, "renamed")
    be = backend_for(settings, inst)
    if be.is_running() or be.apps_running():
        raise GdlError(f"'{old}' is running (or its GUI app is open). Stop / close it first.")
    target = inst.state_dir.with_name(new)
    if target.exists():
        raise GdlError(f"{target} is in the way (files of an earlier '{new}'?). Free disk space lists it.")
    rebuild = False
    in_menu = be.in_menu()
    if in_menu:
        be.remove_from_menu(out)
    if inst.backend == "container":  # the container is named after the workbench: the next start makes a new one
        try:
            argv, env = be.compose("down")
            subprocess.run(argv, env=env, capture_output=True)
        except GdlError:
            pass
    elif isinstance(be, Pixi):
        be._refuse_while_building()
        if be.owns_env() and be.installed():
            be.clean(out)
            rebuild = True
        Pixi._prefixes.pop(str(be.own_project(inst) / "pixi.toml"), None)
    if inst.state_dir.exists():
        inst.state_dir.rename(target)
    settings.rename_workbench(old, new)
    from . import journal
    journal.add(settings.get(new), "renamed", "Renamed", [f"~ Name: {old} → {new}"])
    for other in settings.names():  # QGIS workbenches that take their GRASS from it follow the new name
        if settings.get(other).grass_from == old:
            settings.update(settings.get(other), grass_from=new)
    _retag(settings, inst, settings.get(new), move=True)
    out(f"Renamed '{old}' to '{new}'." + (" Its own env goes with it: Build (b) installs it again." if rebuild else ""))
    if in_menu:
        try:
            backend_for(settings, settings.get(new)).add_to_menu(out)
        except GdlError as e:
            out(f"Could not put it back into the app menu: {e}")
    return rebuild


def duplicate(settings: Settings, name: str, new: str) -> bool:
    """A new workbench with the same settings (its own port) and, for an own pixi env,
    the same manifest + lock. True = it has an own env to build."""
    _check_name(settings, new)
    src = _workbench(settings, name, "duplicated")
    from .config import KEYS
    copy = settings.new_workbench(new)
    copy = settings.update(copy, **{k: getattr(src, k) for k in KEYS if k != "port"})
    from . import journal
    journal.add(copy, "created", "Duplicated", [f"a copy of '{name}'"])
    own = src.backend == "pixi" and Pixi(settings, src).owns_env()
    if own:
        from .recipe import capture_env, write_env_project
        write_env_project(copy, *capture_env(src))
        settings.update(copy)  # front end: what the copied mix has
    _retag(settings, src, copy, move=False)  # its own image tag: a rebuild of one leaves the other alone
    if (src.state_dir / "app-profile").is_dir():  # own QGIS/GRASS settings and plugins
        shutil.copytree(src.state_dir / "app-profile", copy.state_dir / "app-profile", symlinks=True)
    return own


# ── quitting the manager ───────────────────────────────────────────────────────

def running(settings: Settings) -> list[tuple[str, str, bool]]:
    """Running workbenches as (name, what runs, stops with the manager). GUI apps are never
    listed: they are windows of their own, closed by the user."""
    found = []
    for name in settings.names():
        inst = settings.get(name)
        if app_only(inst):
            continue
        try:
            if not backend_for(settings, inst).is_running():
                continue
        except GdlError:
            continue
        if inst.is_service:
            what = f"{inst.template}, port {inst.port}"
        elif inst.frontend == "none":
            what = "shell only"
        else:
            what = f"{FRONTENDS.get(inst.frontend, inst.frontend)} on {inst.port}"
        found.append((name, what, inst.on_quit == "stop"))
    return found


def stop_all(settings: Settings, names: list[str], out: Out) -> None:
    """Stop these workbenches (the ones still running) after the manager closed."""
    for name in names:
        try:
            be = backend_for(settings, settings.get(name))
            if be.is_running():
                out(f"Stopping {name} ...")
                be.stop(lambda _: None)
        except GdlError as e:
            out(f"{name}: {e}")
