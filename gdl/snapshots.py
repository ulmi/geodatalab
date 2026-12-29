"""Snapshots: keep a workbench's environment as it is, go back to it later.

A snapshot is a recipe (recipe.py) in .gdl/<workbench>/snapshots/, made only on
request, never automatically. Workspace and data folders are not part of it.
- pixi: the recipe holds the env's manifest + lock. Restoring writes them back
  as this workbench's own env project and builds it.
- container: the current image gets its own tag, geodatalab:snap-<workbench>-<id>
  (layers are shared, so it costs next to nothing); restoring points the
  workbench's image tag at it. Deleting the snapshot removes that tag.
Undo points (journal.py) are the same thing made automatically before a change to the
env, kept in .gdl/<workbench>/history/ (container tag geodatalab:undo-<workbench>-<id>).
"""
from __future__ import annotations

import dataclasses
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .backends import Container, Pixi, capture
from .config import GdlError, Workbench, host_platform, own_env_profile
from .recipe import Recipe, capture_env, capture_recipe, profile_note, write_env_project


@dataclass
class Snapshot:
    id: str  # file name without suffix: the time it was taken
    path: Path
    recipe: Recipe

    @property
    def when(self) -> str:
        return self.recipe.created.replace("T", " ")[:16]


def folder(inst: Workbench, undo: bool = False) -> Path:
    return inst.state_dir / ("history" if undo else "snapshots")


def listing(inst: Workbench, undo: bool = False) -> list[Snapshot]:
    """Newest first. Unreadable files are left alone and not listed."""
    out = []
    for p in sorted(folder(inst, undo).glob("*.toml"), key=lambda p: p.stem, reverse=True):
        try:
            out.append(Snapshot(p.stem, p, Recipe.load(p)))
        except (GdlError, OSError, UnicodeDecodeError):
            continue
    return out


def get(inst: Workbench, id: str, undo: bool = False) -> Snapshot:
    for s in listing(inst, undo):
        if s.id == id:
            return s
    raise GdlError(f"'{inst.name}' has no {'undo point' if undo else 'snapshot'} '{id}'.")


def snap_tag(inst: Workbench, id: str, undo: bool = False) -> str:
    return f"{'undo' if undo else 'snap'}-{inst.name}-{id}"


def image_users(settings, ref: str) -> list[str]:
    """Container workbenches that start from image `ref` now."""
    from .render import image
    insts = [settings.get(n) for n in (settings.names() if settings.exists else [])]
    return [i.name for i in insts if i.backend == "container" and not i.is_service and image(i) == ref]


def delete(inst: Workbench, id: str, settings=None, undo: bool = False) -> None:
    snap = get(inst, id, undo)
    if snap.recipe.image:  # a container snapshot: its image tag goes too
        if settings and (users := image_users(settings, snap.recipe.image)):
            raise GdlError(f"{', '.join(users)} starts from this snapshot's image. Restore another "
                           "snapshot or Build first.")
        rt = Container(settings, inst).rt
        if capture([rt, "image", "inspect", "-f", "{{.Id}}", snap.recipe.image]):
            r = subprocess.run([rt, "rmi", snap.recipe.image], capture_output=True, text=True)
            if r.returncode:
                raise GdlError(f"Could not remove {snap.recipe.image}: {r.stderr.strip()}")
    snap.path.unlink()
    if not undo:
        from . import journal
        journal.add(inst, "snapshot", "Snapshot deleted", [f"the snapshot of {snap.when}"
                                                          + (f" ({snap.recipe.label})" if snap.recipe.label else "")])


def images(inst: Workbench) -> list[str]:
    """Image tags kept by the container snapshots and undo points of `inst`."""
    return [s.recipe.image for s in listing(inst) + listing(inst, undo=True) if s.recipe.image]


def _check(inst: Workbench) -> None:
    if inst.is_service:
        raise GdlError("Services have no environment to snapshot (their data is in a volume).")


def hand_installed(prefix: Path) -> list[str]:
    """Python packages someone `pip install`ed into the env: not in any lock."""
    found = []
    for pattern in ("lib/python*/site-packages/*.dist-info", "Lib/site-packages/*.dist-info"):
        for d in prefix.glob(pattern):
            try:
                by_pip = (d / "INSTALLER").read_text(errors="replace").strip() == "pip"
            except OSError:
                continue
            if by_pip:
                found.append("==".join(d.name.removesuffix(".dist-info").rsplit("-", 1)))
    return sorted(found)


def versions(lock: str, platform: str) -> dict[str, str]:
    """{package: version} of the 'default' env of a one-env pixi.lock, from the file names."""
    out: dict[str, str] = {}
    plat = None
    for line in lock.partition("\npackages:\n")[0].splitlines():
        if line.startswith("      ") and not line.startswith(("       ", "      -")):
            plat = line.strip().rstrip(":")
        elif plat == platform and line.startswith(("      - conda: ", "      - pypi: ")):
            kind, _, url = line.strip()[2:].partition(": ")
            name = url.split("#")[0].rstrip("/").rsplit("/", 1)[-1]
            if kind == "conda":  # name-version-build.conda
                parts = name.removesuffix(".conda").removesuffix(".tar.bz2").rsplit("-", 2)
            else:  # wheel name-version-tags.whl, or sdist name-version.tar.gz
                parts = name.removesuffix(".tar.gz").removesuffix(".zip").split("-")
                parts[0] = parts[0].replace("_", "-").lower()
            if len(parts) > 1:
                out[parts[0]] = parts[1]
    return out


def changes(now: dict[str, str], then: dict[str, str]) -> list[str]:
    """What restoring does, going from the versions `now` to `then`."""
    return ([f"+ {n} {then[n]}" for n in sorted(then.keys() - now.keys())]
            + [f"- {n} {now[n]}" for n in sorted(now.keys() - then.keys())]
            + [f"~ {n} {now[n]} → {then[n]}" for n in sorted(now.keys() & then.keys()) if now[n] != then[n]])


def current_versions(inst: Workbench) -> dict[str, str]:
    """Locked versions of the env `inst` is on now ({} = nothing locked yet)."""
    try:
        return versions(capture_env(inst)[1], host_platform())
    except (GdlError, OSError):
        return {}


def _env_made_for(inst: Workbench) -> str | None:
    """The profile the workbench's own env was made for (None = no own env)."""
    d = Pixi.own_project(inst)
    if not (d / "pixi.toml").exists():
        return None
    try:
        return (d / "profile").read_text().strip()
    except OSError:
        return inst.profile


def take(settings, inst: Workbench, label: str = "", undo: bool = False) -> Snapshot:
    _check(inst)
    if inst.backend == "pixi":
        Pixi(settings, inst)._refuse_while_building()
        made_for = _env_made_for(inst)
        if made_for not in (None, inst.profile) or (made_for is None and own_env_profile(inst.profile)):
            raise GdlError("Build first: there is no env for the current profile yet.")
    elif not Container(settings, inst).installed():
        raise GdlError("Build first: there is no image for this workbench yet.")
    r = capture_recipe(inst, label.strip())
    d = folder(inst, undo)
    d.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    id, n = stamp, 1
    while (d / f"{id}.toml").exists():
        n += 1
        id = f"{stamp}-{n}"
    if inst.backend == "pixi":
        r.pip = hand_installed(Pixi(settings, inst).prefix())
    else:
        be, new = Container(settings, inst), f"geodatalab:{snap_tag(inst, id, undo)}"
        res = subprocess.run([be.rt, "tag", r.image, new], capture_output=True, text=True)
        if res.returncode:
            raise GdlError(f"Could not tag {r.image}: {res.stderr.strip()}")
        r.image = new
    r.save(d / f"{id}.toml")
    if not undo:
        from . import journal
        journal.add(inst, "snapshot", "Snapshot taken", [r.label] if r.label else [], ref=id)
    return Snapshot(id, d / f"{id}.toml", r)


def restore(settings, inst: Workbench, id: str, out, build: bool = True, undo: bool = False) -> None:
    _check(inst)
    snap = get(inst, id, undo)
    if snap.recipe.image or inst.backend == "container":
        return _restore_image(settings, inst, snap, out)
    be = Pixi(settings, inst)
    if be.is_running() or be.apps_running():
        raise GdlError(f"'{inst.name}' is running (or one of its GUI apps is open). "
                       "Stop / close it before restoring.")
    be._refuse_while_building()
    r = snap.recipe
    profile = r.settings.get("profile") or inst.profile
    if not versions(r.lock, host_platform()):
        raise GdlError(f"This snapshot has no packages for {host_platform()}.")
    if note := profile_note(profile):
        out(note)
    target = dataclasses.replace(inst, profile=profile)
    out(f"Restoring the env of '{inst.name}' to {'how it was on' if undo else 'the snapshot of'} {snap.when} ...")
    write_env_project(target, r.manifest, r.lock)
    inst = settings.update(inst, profile=profile, frontend=r.settings.get("frontend", inst.frontend))
    if build:
        be = Pixi(settings, inst)
        be.keep_lock = True  # exactly the snapshot, even if profiles.toml moved on
        be.build(out)
        if extra := hand_installed(be.prefix()):
            out(f"Note: installed by hand with pip, not part of any snapshot: {', '.join(extra)}")
    if r.pip:
        out(f"Note: when the snapshot was taken, these had been added with pip and are not restored: "
            f"{', '.join(r.pip)}")


def _restore_image(settings, inst: Workbench, snap: Snapshot, out) -> None:
    r = snap.recipe
    if inst.backend != "container" or not r.image:
        raise GdlError("This snapshot was taken on the other backend: switch back to "
                       f"{r.settings.get('backend', '?')} to restore it.")
    be = Container(settings, inst)
    if be.is_running():
        raise GdlError(f"'{inst.name}' is running. Stop it before restoring.")
    if be.image_profile(r.image) is None:
        raise GdlError(f"The snapshot's image {r.image} is gone (removed outside geodatalab?).")
    profile = r.settings.get("profile", inst.profile)  # the image is the whole env: no profile lookup needed
    settings.update(inst, profile=profile, image_tag=r.image.split(":", 1)[1],
                    frontend=r.settings.get("frontend", inst.frontend))
    out(f"'{inst.name}' now starts from {r.image} (the image of {snap.when}). Start it to use it.")
