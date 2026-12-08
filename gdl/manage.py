"""Rename and duplicate instances (workbenches; a service's data volume is named
after it, so services are only ever created and deleted)."""
from __future__ import annotations

import shutil
import subprocess

from .backends import Container, Out, Pixi, backend_for, instance_tag
from .config import INSTANCE_RE, GdlError, Settings


def _check_name(settings: Settings, new: str) -> None:
    if not INSTANCE_RE.match(new):
        raise GdlError("Instance names: lowercase letters, digits and '-' (up to 31).")
    if new == "default":
        raise GdlError("'default' is the instance the others inherit from: pick another name.")
    if new in settings.names():
        raise GdlError(f"Instance '{new}' already exists.")


def _retag(settings: Settings, src, dst, move: bool) -> bool:
    """A container workbench on its own image tag: give `dst` its own tag of that image
    (and drop the old one when moving). False = nothing to do, or the image is missing."""
    if src.backend != "container" or src.image_tag != instance_tag(src):
        return False
    rt = Container(settings, src).rt
    old, new = f"geodatalab:{instance_tag(src)}", f"geodatalab:{instance_tag(dst)}"
    if subprocess.run([rt, "tag", old, new], capture_output=True).returncode:
        return False
    if move:
        subprocess.run([rt, "rmi", old], capture_output=True)
    settings.update(settings.get(dst.name), image_tag=instance_tag(dst))
    return True


def _workbench(settings: Settings, name: str, what: str):
    inst = settings.get(name)
    if inst.is_service:
        raise GdlError(f"Services can't be {what}: their data volume is named after them. "
                       "Create a new one with New instance.")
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
    if inst.backend == "container":  # the container is named after the instance: the next start makes a new one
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
    settings.rename_instance(old, new)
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
    copy = settings.new_instance(new)
    copy = settings.update(copy, **{k: getattr(src, k) for k in KEYS if k != "port"})
    own = src.backend == "pixi" and Pixi(settings, src).owns_env()
    if own:
        from .recipe import capture_env, write_env_project
        write_env_project(copy, *capture_env(src))
        settings.update(copy)  # front end: what the copied mix has
    _retag(settings, src, copy, move=False)  # its own image tag: a rebuild of one leaves the other alone
    if (src.state_dir / "app-profile").is_dir():  # own QGIS/GRASS settings and plugins
        shutil.copytree(src.state_dir / "app-profile", copy.state_dir / "app-profile", symlinks=True)
    return own
