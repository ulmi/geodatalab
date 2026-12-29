"""Packages picker (pixi): give a workbench its own mix of bundles plus extra
packages, instead of its profile's.

The choice lives in the workbench's own env project (.gdl/<workbench>/env/, see
recipe.py) as [tool.geodatalab] in its pixi.toml, so it travels with recipes.
The manifest is generated from requirements/profiles.toml by the same code as
the shared pixi.toml (gen_pixi.resolve) and locked for this machine only.
Applying seeds the lock with the env the workbench runs now, so packages it
already has keep their versions.

Extras: conda-forge match specs ("qgis", "pyproj>=3.7") or "pypi:<requirement>".
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import tomli_w

from .backends import Pixi, gen, progress, run
from .config import (ROOT, GdlError, Workbench, bundle_info, host_platform, own_choice, own_env_profile,
                     pixi_env_location, profile_info, write_pixi_env_location)
from .recipe import capture_env

PYTHON_PIP = ['python = "{python}"', 'pip = "*"']


def bundles() -> list[str]:
    """Every bundle in profiles.toml, file order."""
    from .config import _PROFILE_DATA
    return list(_PROFILE_DATA.get("bundle", {}))


def needs(b: str) -> list[str]:
    return list(bundle_info(b).get("needs", []))


def with_needs(picked: list[str]) -> list[str]:
    """picked + every bundle they need (also what those need)."""
    out = list(picked)
    for b in out:  # grows while it runs
        out += [n for n in needs(b) if n not in out]
    return out


def needed_by(b: str, picked: list[str]) -> list[str]:
    """Picked bundles that can't stay without `b` (directly or through another)."""
    gone = {b}
    changed = True
    while changed:
        changed = False
        for p in picked:
            if p not in gone and gone & set(needs(p)):
                gone.add(p)
                changed = True
    return [p for p in picked if p in gone and p != b]


def _vkey(v: str) -> tuple:
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"[._-]", v))


def search(term: str, platform: str | None = None) -> list[tuple[str, str, str]]:
    """conda-forge packages matching `term` (a part of the name, or a pattern with *):
    [(name, newest version, "noarch" or the platform)], best matches first. [] = none."""
    term = term.strip().lower()
    if not term:
        return []
    pattern = term if any(c in term for c in "*?") else f"*{term}*"
    plat = platform or host_platform()
    try:
        r = subprocess.run([Pixi.exe(), "search", "--json", "-p", plat, pattern], capture_output=True,
                           text=True, errors="replace", env=Pixi.clean_env(), timeout=90)
    except subprocess.TimeoutExpired:
        raise GdlError("Searching conda-forge took too long (no internet?).") from None
    if r.returncode:
        if "No packages found" in r.stdout + r.stderr:
            return []
        raise GdlError("Searching conda-forge failed: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    text = r.stdout[r.stdout.find("{"):]  # pixi may print "Using channels" first
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        raise GdlError("pixi search gave an answer gdl can't read.") from None
    best: dict[str, tuple[str, str]] = {}
    for subdir, records in data.items():
        for rec in records:
            name, ver = rec.get("name", ""), str(rec.get("version", ""))
            if name and (name not in best or _vkey(ver) > _vkey(best[name][0])):
                best[name] = (ver, subdir)
    bare = term.strip("*?")
    rank = lambda n: (n != bare, not n.startswith(bare), len(n), n)  # noqa: E731
    return [(n, *best[n]) for n in sorted(best, key=rank)]


def current(inst: Workbench) -> tuple[list[str], list[str]]:
    """(bundles, extras) the workbench runs: its own choice, else its profile's bundles."""
    choice = own_choice(inst)
    if choice:
        return choice["bundles"], choice["extras"]
    return list(profile_info(inst.profile).get("bundles", [])), []


def parse_extras(text: str) -> list[str]:
    """'qgis "pyproj>=3.7" pypi:foo' -> specs; one per whitespace-separated word, commas too."""
    return [w for w in re.split(r"\s+|,(?=\s*[A-Za-z])|,$", text.strip()) if w]


def make_spec(name: str, version: str, pypi: bool) -> str:
    """The extra-package spec for the picker's fields: '3.7' (or '=3.7') means any 3.7.x,
    '==3.7' exactly that. (pixi reads a bare conda '3.7' as exact, with a warning.)"""
    version = version.replace(" ", "")
    if version[:1].isdigit() or (version[:1] == "=" and version[:2] != "=="):
        version = version.lstrip("=").removesuffix(".*") + ".*"
        version = ("==" if pypi else "=") + version
    return ("pypi:" if pypi else "") + name + version


def split_spec(spec: str) -> tuple[str, str, bool]:
    """spec -> (name, version constraint, from PyPI)."""
    pypi = spec.startswith("pypi:")
    body = spec[5:] if pypi else spec
    m = re.match(r"[^<>=!~*\s]*", body)
    return m.group(0), body[m.end():], pypi


def manifest(inst: Workbench, picked: list[str], extras: list[str]) -> str:
    """pixi.toml for `inst` with these bundles + extras, for this machine's platform."""
    g = gen()
    unknown = [b for b in picked if b not in bundles()]
    if unknown:
        raise GdlError(f"Unknown bundle(s): {', '.join(unknown)}.")
    try:
        conda, targets, pypi, plats, chans = g.resolve(g.load()[0], picked, extras)
    except ValueError as e:
        raise GdlError(f"Extra packages: {e}.") from None
    here = host_platform()
    if here not in plats:
        raise GdlError(f"This mix is not available on pixi for {here} (only {', '.join(plats)}): "
                       "a bundle needs a package conda-forge lacks here (R/Julia ones are linux-64 only).")
    lines = [f"# geodatalab env of workbench '{inst.name}': bundles + extras picked in Settings → Packages.",
             "# Generated by the geodatalab manager from requirements/profiles.toml; change it there,",
             "# not here (Apply rewrites this file).", "",
             "[workspace]", f'name = "{inst.name}"',
             "channels = [" + ", ".join(f'"{c}"' for c in [*chans, "conda-forge"]) + "]", f'platforms = ["{here}"]', "",
             "[dependencies]", *(l.format(python=g.PYTHON) for l in PYTHON_PIP), *conda.values()]
    if targets.get(here):
        lines += ["", f"[target.{here}.dependencies]", *targets[here]]
    if pypi:
        lines += ["", "[pypi-dependencies]", *pypi.values()]
    lines += ["", tomli_w.dumps({"tool": {"geodatalab": {"profile": inst.profile, "bundles": picked,
                                                         "extras": extras}}}).rstrip(), ""]
    return "\n".join(lines)


def diff(inst: Workbench, picked: list[str], extras: list[str]) -> str:
    """'+gis -maps · extras +qgis' against what the workbench runs now ('' = no change)."""
    old_b, old_x = current(inst)
    picked = [b for b in bundles() if b in with_needs(picked)]
    parts = [f"+{b}" for b in picked if b not in old_b] + [f"-{b}" for b in old_b if b not in picked]
    xs = [f"+{x}" for x in extras if x not in old_x] + [f"-{x}" for x in old_x if x not in extras]
    return " ".join(parts) + (" · extras " + " ".join(xs) if xs else "")


def apply(settings, inst: Workbench, picked: list[str], extras: list[str], out, build: bool = True) -> bool:
    """Give `inst` an own env with these bundles + extras (or return it to the shared
    profile env when they equal the profile's), lock it, and build it.
    False = nothing to do. A failed solve leaves the previous env as it was."""
    if inst.backend != "pixi" or inst.is_service:
        raise GdlError("Packages can be picked for pixi workbenches only (containers: later).")
    be = Pixi(settings, inst)
    if be.is_running() or be.apps_running():
        raise GdlError(f"'{inst.name}' is running (or one of its GUI apps is open). "
                       "Stop / close it before changing its packages.")
    picked = [b for b in bundles() if b in with_needs(picked)]  # + what they need; file order, no repeats
    extras = list(dict.fromkeys(extras))
    profile_bundles = list(profile_info(inst.profile).get("bundles", []))
    d = Pixi.own_project(inst)
    if picked == profile_bundles and not extras and not own_env_profile(inst.profile):
        if own_choice(inst) is None:
            out("Same as the profile: nothing to change.")
            return False
        out(f"Back to the profile: a fresh copy of '{inst.env_name}' from pixi.lock, still only for '{inst.name}'.")
        shutil.rmtree(d)
        Pixi._prefixes.pop(str(d / "pixi.toml"), None)
        be.adopt(out)
        settings.update(inst)  # front end: back to one the profile has
        if build:
            be.build(out)
        return True
    solve_own(settings, inst, picked, extras, out)
    if build:
        be.build(out)
    return True


def solve_own(settings, inst: Workbench, picked: list[str], extras: list[str], out) -> None:
    """Write `inst`'s own env project for these bundles + extras and lock it (no install).
    A failed solve restores the previous files."""
    be = Pixi(settings, inst)
    d = Pixi.own_project(inst)
    text = manifest(inst, picked, extras)
    change = diff(inst, picked, extras)
    try:
        _, seed = capture_env(inst)  # keeps the versions of what the workbench has now
    except (GdlError, OSError):  # nothing locked yet (new, or a build stopped early)
        seed = ""
    # keep the previous files (not the folder: its installed .pixi/ lets pixi update in place)
    existed = d.exists()
    files = ("pixi.toml", "pixi.lock", "profile")
    before = {f: (d / f).read_bytes() for f in files if (d / f).exists()}
    d.mkdir(parents=True, exist_ok=True)
    (d / "pixi.toml").write_text(text, encoding="utf-8")
    if seed:
        (d / "pixi.lock").write_text(seed, encoding="utf-8")
    (d / "profile").write_text(inst.profile + "\n")
    write_pixi_env_location(pixi_env_location(ROOT), d)
    Pixi._prefixes.pop(str(d / "pixi.toml"), None)
    out(f"Solving the env of '{inst.name}' ({change or 'regenerated'}) ...")
    progress(0, 0, f"Solving the env of '{inst.name}'")
    try:
        run(be.px("lock", manifest=d / "pixi.toml"), out, env=be.clean_env())
    except GdlError:
        if not existed:
            shutil.rmtree(d)
        else:
            for f in files:
                (d / f).unlink(missing_ok=True)
                if f in before:
                    (d / f).write_bytes(before[f])
        Pixi._prefixes.pop(str(d / "pixi.toml"), None)
        raise GdlError("pixi could not solve this mix (see its message above). Nothing was changed; "
                       "untick a bundle or drop/loosen an extra package.") from None
    out("Wrote its pixi.toml + pixi.lock")
    settings.update(inst)  # front end: one this mix has


def describe(b: str) -> str:
    info = bundle_info(b)
    notes = [n for n in (info.get("pixi_missing"),) if n]
    if needs(b):
        notes.insert(0, "needs " + ", ".join(needs(b)))
    return info.get("description", "") + (f"  ({'; '.join(notes)})" if notes else "")
