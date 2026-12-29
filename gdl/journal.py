"""History journal: everything that changed in a workbench, one JSON line per change in
.gdl/<workbench>/history.jsonl (it moves with a rename, goes with a delete).

- packages: every operation that can change the env (Build, Lock, Update, Packages, Restore,
  Undo, opening a GUI app that installs first) runs inside `env_change`, which compares the
  locked versions before and after and keeps an *undo point*: a recipe of the env as it was
  (`snapshots.take(undo=True)`, in .gdl/<workbench>/history/), restored exactly like a snapshot.
  Nothing changed = no entry and the undo point is dropped again.
- settings: `Settings.update` records what differs from the saved values (data folders,
  profile, front end, workspace, ...). Service environment values are never written (passwords):
  only which keys changed.
- snapshots taken / deleted, the workbench created / renamed.
Workspace and data *contents* are never part of it: only where the folders point.
"""
from __future__ import annotations

import contextlib
import json
from datetime import datetime
from pathlib import Path

# undo points kept per workbench (oldest go first): a pixi one is text (a few hundred KB),
# a container one keeps the old image's layers alive (GBs), so only the last few
KEEP_UNDO = {"pixi": 20, "container": 2}
FOLD_SECONDS = 10  # settings saved this soon after "created" are part of creating it

LABELS = {"backend": "Backend", "profile": "Profile", "frontend": "Front end", "port": "Port",
          "workspace": "Workspace", "open": "Opens in", "image_tag": "Image tag", "image": "Image",
          "template": "Template", "shm_size": "Shared memory", "memory": "Memory limit",
          "memory_reserve": "Memory reserve", "cpus": "CPUs", "app_profile": "App settings",
          "storage": "Database folder", "on_quit": "When gdl quits", "grass_from": "GRASS tools in QGIS",
          "kind": "Kind"}
SHOWN = {"app_profile": {"": "your normal ones", "own": "own for this workbench"},
         "on_quit": {"": "keep running", "stop": "stop it"}}


def path(inst) -> Path:
    return inst.state_dir / "history.jsonl"


def _now() -> datetime:
    return datetime.now()


def add(inst, kind: str, title: str, details=(), undo: str = "", ref: str = "", note: str = "") -> dict:
    """Append one entry. `undo` = the undo point that brings back the env from before it;
    `ref` = a snapshot id (snapshot entries); `note` = one line of context (shown with the details)."""
    when = _now()
    entry = {"id": when.strftime("%Y%m%d-%H%M%S-%f"), "when": when.isoformat(timespec="seconds"),
             "kind": kind, "title": title, "details": list(details), "undo": undo, "ref": ref, "note": note}
    p = path(inst)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def entries(inst) -> list[dict]:
    """Newest first. A broken line (a crash mid-write) is skipped, never fatal."""
    try:
        lines = path(inst).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and "id" in e:
            out.append(e)
    return out[::-1]


def get(inst, id: str) -> dict:
    from .config import GdlError
    for e in entries(inst):
        if e["id"] == id:
            return e
    raise GdlError(f"'{inst.name}' has no history entry '{id}' (gdl history lists them).")


# ── settings ───────────────────────────────────────────────────────────────────

def _show(key: str, v) -> str:
    if key in SHOWN:
        return SHOWN[key].get(v, str(v))
    return str(v) if v not in ("", None, 0) else "—"


def settings_diff(before, after) -> list[str]:
    """Readable lines for what differs between two versions of a workbench."""
    from .config import KEYS
    lines = []
    for k in KEYS:
        old, new = getattr(before, k), getattr(after, k)
        if k == "port":  # a workbench that listens on nothing reads as 8888 but has no port
            old, new = (old if before.needs_port else 0), (new if after.needs_port else 0)
        if k == "data":
            olds, news = {d.name: d for d in old}, {d.name: d for d in new}
            for n in news.keys() - olds.keys():
                lines.append(f"+ data folder {n}: {news[n].path}" + ("  (read-only)" if news[n].ro else ""))
            for n in olds.keys() - news.keys():
                lines.append(f"- data folder {n}: {olds[n].path}")
            for n in sorted(olds.keys() & news.keys()):
                o, w = olds[n], news[n]
                if o.path != w.path:
                    lines.append(f"~ data folder {n}: {o.path} → {w.path}")
                if o.ro != w.ro:
                    lines.append(f"~ data folder {n}: " + ("read-only" if w.ro else "writable"))
        elif k == "env":  # a service's environment holds passwords: names only
            changed = sorted(n for n in old.keys() | new.keys() if old.get(n) != new.get(n))
            if changed:
                lines.append(f"~ Environment: {', '.join(changed)} changed")
        elif old != new:
            lines.append(f"~ {LABELS.get(k, k)}: {_show(k, old)} → {_show(k, new)}")
    return lines


def settings_changed(inst, before) -> None:
    """Record a settings save (called by Settings.update with the saved version)."""
    if before is None:
        return
    lines = settings_diff(before, inst)
    if not lines:
        return
    last = entries(inst)[:1]
    if last and last[0]["kind"] == "created" and \
            (_now() - datetime.fromisoformat(last[0]["when"])).total_seconds() < FOLD_SECONDS:
        _rewrite_last(inst, details=last[0]["details"] + lines)  # the wizard's settings: part of creating it
        return
    add(inst, "settings", "Settings", lines)


def _rewrite_last(inst, **changes) -> None:
    p = path(inst)
    lines = p.read_text(encoding="utf-8").splitlines()
    e = json.loads(lines[-1])
    e.update(changes)
    lines[-1] = json.dumps(e, ensure_ascii=False)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ── packages ───────────────────────────────────────────────────────────────────

def image_versions(lock_text: str) -> dict[str, str]:
    """{package: version} from an image's uv lock (name==version lines)."""
    out = {}
    for line in lock_text.splitlines():
        name, sep, ver = line.strip().partition("==")
        if sep and name and not name.startswith("#"):
            out[name.lower()] = ver.split(";")[0].strip()
    return out


def env_state(settings, inst) -> dict:
    """What the env is now: {versions, image}. pixi: the locked versions; container: the image
    id and the Python packages of the lock it was built from (kept at each build)."""
    from .snapshots import current_versions
    if inst.is_service:
        return {"versions": {}, "image": ""}
    if inst.backend == "pixi":
        from .backends import Pixi
        return {"versions": current_versions(inst) if Pixi(settings, inst).installed() else {}, "image": ""}
    from .backends import Container, capture
    from .render import image
    try:
        img = capture([Container(settings, inst).rt, "image", "inspect", "-f", "{{.Id}}", image(inst)])
    except Exception:  # no runtime: nothing to compare
        img = ""
    lock = inst.state_dir / "image.lock"
    return {"versions": image_versions(lock.read_text(encoding="utf-8")) if img and lock.exists() else {},
            "image": img}


@contextlib.contextmanager
def env_change(settings, name: str, title: str, out=lambda line: None, note: str = ""):
    """Around an operation that may change the env of workbench `name`: afterwards, an entry
    with what changed and an undo point to go back (also when the operation failed halfway)."""
    from . import snapshots
    from .config import GdlError
    inst = settings.get(name)
    if inst.is_service:
        yield
        return
    before = env_state(settings, inst)
    point = None
    if before["versions"] or before["image"]:
        try:
            point = snapshots.take(settings, inst, f"before {title}", undo=True)
        except GdlError:  # e.g. the env was made for another profile: no undo for this one
            point = None
    failed = False
    try:
        yield
    except BaseException:
        failed = True
        raise
    finally:
        try:
            inst = settings.get(name)
            after = env_state(settings, inst)
            diff = snapshots.changes(before["versions"], after["versions"])
            if not diff and before["image"] == after["image"]:
                if point:
                    snapshots.delete(inst, point.id, settings, undo=True)
            else:
                if not before["versions"] and not before["image"]:
                    details = [f"installed: {len(after['versions'])} packages"]
                else:
                    details = diff or ["new image: same Python packages (system packages may differ)"]
                add(inst, "packages", title + ("  (failed partway)" if failed else ""), details,
                    undo=point.id if point else "", note=note)
                prune(settings, inst)
        except (GdlError, OSError) as e:  # the journal never breaks the operation itself
            out(f"(History: could not record this change: {e})")


def prune(settings, inst) -> None:
    """Keep the newest KEEP_UNDO undo points; an entry whose point is gone can't be undone."""
    from . import snapshots
    from .config import GdlError
    points = snapshots.listing(inst, undo=True)  # newest first
    keep = KEEP_UNDO["container" if inst.backend == "container" else "pixi"]
    for p in points[keep:]:
        try:
            snapshots.delete(inst, p.id, settings, undo=True)
        except GdlError:  # in use (the workbench starts from it): kept
            pass


def can_undo(inst, entry: dict) -> bool:
    return bool(entry.get("undo")) and (inst.state_dir / "history" / f"{entry['undo']}.toml").exists()


def undo(settings, inst, id: str, out, build: bool = True) -> None:
    """Go back to the env from before entry `id` (itself recorded, so it can be undone too)."""
    from . import snapshots
    from .config import GdlError
    e = get(inst, id)
    if not can_undo(inst, e):
        raise GdlError("This change can't be undone any more (its undo point was removed: only the "
                       f"newest {KEEP_UNDO['container' if inst.backend == 'container' else 'pixi']} are kept).")
    when = e["when"].replace("T", " ")[:16]
    what = e["title"]  # undoing an undo is a redo, and back
    title = f"Redo: {what[6:]}" if what.startswith("Undo: ") else \
        f"Undo: {what[6:]}" if what.startswith("Redo: ") else f"Undo: {what}"
    with env_change(settings, inst.name, title, out, note=f"back to how it was before \"{what}\" of {when}"):
        snapshots.restore(settings, inst, e["undo"], out, build=build, undo=True)
