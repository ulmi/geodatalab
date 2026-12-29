"""Settings (geodatalab.toml), workbenches and the legacy .geodatalab migration.

geodatalab.toml holds the default workbench at the top level and named
workbenches under [workbench.<name>], each storing only what differs from the
default (plus its own port). Settings for gdl itself (not per workbench) live
in [gdl]. Example: geodatalab.example.toml.

Where pixi puts environments is pixi's own setting (`detached-environments`
in <checkout>/.pixi/config.toml), read and written here but never copied into
geodatalab.toml: on a noexec drive it must exist before gdl can run at all.
"""
from __future__ import annotations

import os
import re
import secrets
import shlex
import socket
import sys
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

import tomli_w

ROOT = Path(__file__).resolve().parent.parent
STATE_ROOT = ROOT / ".gdl"
GDL_PYTHON = "3.13"  # debian:trixie python3 — keep in sync with PYTHON in envs/pixi/gen_pixi.py

# Profiles = lists of bundles, defined in requirements/profiles.toml (name -> description, file order)
_PROFILE_DATA = tomllib.loads((ROOT / "requirements" / "profiles.toml").read_text(encoding="utf-8"))
PROFILES = {k: v.get("description", "") for k, v in _PROFILE_DATA.get("profile", {}).items()}


def profile_has(profile: str, bundle: str) -> bool:
    """Whether a profile includes a bundle (e.g. 'saga', 'julia')."""
    return bundle in _PROFILE_DATA.get("profile", {}).get(profile, {}).get("bundles", [])


def profile_field(profile: str, field_name: str) -> list[str]:
    """One field (e.g. 'cran') of every bundle of a profile, in order, without repeats."""
    out: list[str] = []
    for b in _PROFILE_DATA.get("profile", {}).get(profile, {}).get("bundles", []):
        out += [x for x in _PROFILE_DATA["bundle"].get(b, {}).get(field_name, []) if x not in out]
    return out


# Front ends (how you work with a workbench): "none" + profiles.toml [frontend.*]
FRONTENDS = {**{k: v.get("label", k) for k, v in _PROFILE_DATA.get("frontend", {}).items()},
             "none": "None (shell only)"}
_OLD_MODES = {"lab": "jupyterlab", "server": "jupyterlab", "idle": "none"}  # `mode` before front ends


def profile_frontends(profile: str) -> list[str]:
    """Front ends a profile can run: those whose bundle it has, then "none"."""
    return [k for k, v in _PROFILE_DATA.get("frontend", {}).items()
            if profile_has(profile, v.get("bundle", ""))] + ["none"]


def default_frontend(profile: str) -> str:
    return profile_frontends(profile)[0]


# A workbench runs its profile's bundles, unless the Packages panel gave it its
# own env project: then [tool.geodatalab] in .gdl/<workbench>/env/pixi.toml has
# the bundles + extra packages picked (only while the profile is still the one
# the env was made from: a profile change returns to the shared env).
def own_choice(inst) -> dict | None:
    """{"bundles": [...], "extras": [...]} picked for `inst`, or None (profile's bundles)."""
    if getattr(inst, "backend", "") != "pixi":
        return None
    d = inst.state_dir / "env"
    try:
        if (d / "profile").read_text().strip() != inst.profile:
            return None
        tool = tomllib.loads((d / "pixi.toml").read_text(encoding="utf-8")).get("tool", {}).get("geodatalab")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    return {"bundles": list(tool.get("bundles", [])), "extras": list(tool.get("extras", []))} if tool else None


def workbench_bundles(inst) -> list[str]:
    choice = own_choice(inst)
    return choice["bundles"] if choice else list(profile_info(inst.profile).get("bundles", []))


def workbench_has(inst, bundle: str) -> bool:
    return bundle in workbench_bundles(inst)


def workbench_field(inst, field_name: str) -> list[str]:
    """One field (e.g. 'cran') of every bundle the workbench has, in order, without repeats."""
    out: list[str] = []
    for b in workbench_bundles(inst):
        out += [x for x in bundle_info(b).get(field_name, []) if x not in out]
    return out


def own_env_profile(profile: str) -> bool:
    """Not in the shared pixi.toml (GUI apps): every workbench gets its own env at Build."""
    return bool(_PROFILE_DATA.get("profile", {}).get(profile, {}).get("own_env"))


SHARED_PROFILES = [p for p in PROFILES if not own_env_profile(p)]


def workbench_apps(inst) -> list[dict]:
    """GUI apps the workbench has ({label, command, package}); pixi workbenches only."""
    if getattr(inst, "backend", "") != "pixi" or getattr(inst, "kind", "") == "service":
        return []
    apps: list[dict] = []
    for b in workbench_bundles(inst):
        app = bundle_info(b).get("app")
        if app and app["label"] not in [a["label"] for a in apps]:
            apps.append(dict(app))
    return apps


def app_only(inst) -> bool:
    """A GUI app workbench (QGIS, GRASS): no server, just the app's own window."""
    return not getattr(inst, "is_service", False) and inst.frontend == "none" and bool(workbench_apps(inst))


def wants_linked_grass(inst) -> bool:
    """A QGIS workbench without GRASS of its own: its Processing GRASS tools can come from
    another workbench (`grass_from`). QGIS finds GRASS through PATH on Linux and macOS only."""
    return sys.platform != "win32" and any(a.get("package") == "qgis" for a in workbench_apps(inst)) \
        and not workbench_has(inst, "grass")


def grass_sources(settings, inst) -> list[str]:
    """Workbenches that can lend their GRASS to `inst`: other pixi workbenches with the grass bundle."""
    found = []
    for name in settings.names():
        other = settings.get(name)
        if name != inst.name and other.backend == "pixi" and not other.is_service and workbench_has(other, "grass"):
            found.append(name)
    return found


def workbench_frontends(inst) -> list[str]:
    fronts = _PROFILE_DATA.get("frontend", {})
    if getattr(inst, "backend", "") == "pixi" and getattr(inst, "profile", "") not in PROFILES:
        have = manifest_packages(inst)  # a recipe of a profile this checkout lacks: ask its env
        return [k for k, v in fronts.items() if (bundle_info(v.get("bundle", "")).get("pip") or [""])[0] in have] + ["none"]
    return [k for k, v in fronts.items() if workbench_has(inst, v.get("bundle", ""))] + ["none"]


def manifest_packages(inst) -> set[str]:
    """Package names a workbench's own pixi manifest asks for (any platform), lowercase."""
    try:
        m = tomllib.loads((inst.state_dir / "env" / "pixi.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return set()
    names = set(m.get("dependencies", {})) | set(m.get("pypi-dependencies", {}))
    for t in m.get("target", {}).values():
        names |= set(t.get("dependencies", {}))
    return {n.lower() for n in names}


def profile_info(profile: str) -> dict:
    """The profile's table from profiles.toml (description, group, bundles)."""
    return _PROFILE_DATA.get("profile", {}).get(profile, {})


def bundle_info(bundle: str) -> dict:
    return _PROFILE_DATA.get("bundle", {}).get(bundle, {})


def host_platform() -> str:
    """This machine as a pixi platform name (linux-64, osx-arm64, win-64, ...)."""
    import platform
    import sys
    m = platform.machine().lower()
    return {("linux", "x86_64"): "linux-64", ("linux", "aarch64"): "linux-aarch64",
            ("darwin", "arm64"): "osx-arm64", ("darwin", "x86_64"): "osx-64",
            ("win32", "amd64"): "win-64"}.get((sys.platform, m), f"{sys.platform}-{m}")


def pixi_platforms(profile: str, manifest: Path | None = None, env: str | None = None) -> list[str]:
    """Platforms pixi offers this profile on (the feature's, else the workspace's)."""
    path = manifest or ROOT / "pixi.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return []
    feat = env or re.sub(r"[^a-z0-9-]", "-", profile.lower())
    return data.get("feature", {}).get(feat, {}).get("platforms") or data.get("workspace", {}).get("platforms", [])


def container_missing(profile: str) -> list[str]:
    """Why the image can't have some of this profile's bundles yet (empty = it can)."""
    bundles = _PROFILE_DATA.get("profile", {}).get(profile, {}).get("bundles", [])
    why = [m for b in bundles if (m := _PROFILE_DATA["bundle"].get(b, {}).get("container_missing"))]
    if own_env_profile(profile) and not why:
        why = ["GUI app: pixi env only."]
    return list(dict.fromkeys(why))


# pixi.lock records every package's download size; an installed env takes about this many
# times that on disk (measured 2026-11-29 over all 12 envs on linux-64: 4.0-4.6x).
INSTALLED_PER_DOWNLOAD = 4.2
_LOCK_SIZES: dict = {}   # (path, mtime) -> {(env, platform): download bytes}


def _lock_sizes(lock: Path) -> dict[tuple[str, str], int]:
    """Download size per (environment, platform), read from pixi.lock at text level."""
    try:
        key = (str(lock), lock.stat().st_mtime)
    except OSError:
        return {}
    if key not in _LOCK_SIZES:
        envs_part, _, pkgs_part = lock.read_text(encoding="utf-8").partition("\npackages:\n")
        size, url = {}, None
        for line in pkgs_part.splitlines():
            if m := re.match(r"- (?:conda|pypi): (\S+)", line):
                url = m.group(1)
            elif url and (m := re.match(r"  size: (\d+)$", line)):
                size[url] = int(m.group(1))
        totals: dict[tuple[str, str], int] = {}
        env = plat = None
        for line in envs_part.splitlines():
            if m := re.match(r"  (\S+):$", line):
                env = m.group(1)
            elif m := re.match(r"      (\S+):$", line):
                plat = m.group(1)
            elif env and plat and (m := re.match(r"      - (?:conda|pypi): (\S+)", line)):
                totals[(env, plat)] = totals.get((env, plat), 0) + size.get(m.group(1), 0)
        _LOCK_SIZES.clear()
        _LOCK_SIZES[key] = totals
    return _LOCK_SIZES[key]


def lock_package_count(lock: Path, env: str, platform: str) -> int:
    """How many conda packages `env` has for `platform` in a pixi.lock (0 = unknown)."""
    try:
        envs_part = lock.read_text(encoding="utf-8").partition("\npackages:\n")[0]
    except OSError:
        return 0
    n, cur_env, cur_plat = 0, None, None
    for line in envs_part.splitlines():
        if m := re.match(r"  (\S+):$", line):
            cur_env = m.group(1)
        elif m := re.match(r"      (\S+):$", line):
            cur_plat = m.group(1)
        elif cur_env == env and cur_plat == platform and line.startswith("      - conda: "):
            n += 1
    return n


def env_size_estimate(profile: str, platform: str | None = None) -> int:
    """Estimated disk size (bytes) of the profile's pixi env on a platform (default: this
    machine, else linux-64); 0 = unknown. Also the best guess for an image not built yet."""
    sizes = _lock_sizes(ROOT / "pixi.lock")
    env = re.sub(r"[^a-z0-9-]", "-", profile.lower())
    for plat in (platform,) if platform else (host_platform(), "linux-64"):
        if n := sizes.get((env, plat)):
            return int(n * INSTALLED_PER_DOWNLOAD)
    return 0


# R packages from CRAN (+ r-universe for lasR); installs only the missing ones, fails if any is still missing.
# argv: the package names. Shared with the image (Dockerfile runs the same file).
R_INSTALL = (ROOT / "requirements" / "install_cran.R").read_text(encoding="utf-8")

# DuckDB extensions (profiles.toml `duckdb`: what follows INSTALL, e.g. "pdal FROM community"),
# installed once at build into the user's ~/.duckdb so they load offline. argv: the entries.
DUCKDB_INSTALL = ("import sys, duckdb\n"
                  "for e in sys.argv[1:]:\n"
                  "    duckdb.sql(f'INSTALL {e}'); print('DuckDB extension installed:', e)\n")
# IJulia on pixi (bundle julia). conda-forge julia's activation sets CONDA_JL_HOME and
# CONDA_JL_CONDA_EXE=$CONDA_EXE for conda users; pixi has no CONDA_EXE, so the empty value makes
# Conda.jl's build (an IJulia dependency) fail. Without both, Conda.jl keeps its own (empty, lazy)
# folder in the env's depot. JUPYTER_DATA_DIR puts the kernel in the env, not ~/.local (shared by
# every env). Pkg.build: Pkg.add skips the build when IJulia is there already (a failed earlier try).
IJULIA_INSTALL = ('for k in ("CONDA_JL_CONDA_EXE", "CONDA_JL_HOME"); delete!(ENV, k); end; '
                  'ENV["JUPYTER_DATA_DIR"] = joinpath(ENV["CONDA_PREFIX"], "share", "jupyter"); '
                  'using Pkg; Pkg.add("IJulia"); Pkg.build("IJulia"); using IJulia')
# GTK caches that conda packages make in post-link scripts, which pixi skips: gdk-pixbuf's
# loaders.cache (SVG/TIFF icons), compiled GSettings schemas (GTK file dialogs abort without
# them unless the system has its own), the hicolor icon cache, GTK 3 input methods. Only the
# env's own tools, only for what the env has; a no-op in envs without GTK (GRASS's wxGUI has it).
GTK_CACHES = ("import os, shutil, subprocess, sys\n"
              "pre = os.path.realpath(sys.prefix)\n"
              "lib = os.path.join(pre, 'Library') if os.name == 'nt' else pre\n"
              "done = []\n"
              "def go(what, path, *cmd):\n"
              "    exe = shutil.which(cmd[0])\n"
              "    if os.path.isdir(path) and exe and os.path.realpath(exe).startswith(pre + os.sep) \\\n"
              "            and subprocess.run([exe, *cmd[1:]], capture_output=True).returncode == 0:\n"
              "        done.append(what)\n"
              "go('image loaders', os.path.join(lib, 'lib', 'gdk-pixbuf-2.0'), 'gdk-pixbuf-query-loaders', '--update-cache')\n"
              "s = os.path.join(lib, 'share', 'glib-2.0', 'schemas')\n"
              "go('settings schemas', s, 'glib-compile-schemas', s)\n"
              "i = os.path.join(lib, 'share', 'icons', 'hicolor')\n"
              "go('icon cache', i, 'gtk-update-icon-cache', '-f', '-t', '-q', i)\n"
              "go('input methods', os.path.join(lib, 'lib', 'gtk-3.0'), 'gtk-query-immodules-3.0', '--update-cache')\n"
              "if done: print('GTK caches made (pixi skips post-link scripts):', ', '.join(done))\n")


def gtk_caches_missing(prefix: Path) -> bool:
    """An env with GTK parts but without the caches GTK_CACHES makes (built before it existed)."""
    lib = prefix / "Library" if sys.platform == "win32" else prefix
    loaders = lib / "lib" / "gdk-pixbuf-2.0" / "2.10.0"
    schemas = lib / "share" / "glib-2.0" / "schemas"
    return ((loaders / "loaders").is_dir() and not (loaders / "loaders.cache").exists()) or \
        (any(schemas.glob("*.gschema.xml")) and not (schemas / "gschemas.compiled").exists())


BACKENDS = {
    "container": "Podman / Docker image (full stack incl. SAGA)",
    "pixi": "pixi env on the host, no container (no SAGA yet)",
}
LIMIT_KEYS = ("memory", "memory_reserve", "cpus")
WORKBENCH_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
DATA_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
GDL_KEYS = {"runtime": "", "theme": "gruvbox", "notify": "on", "sort": "name", "updates": "ask"}  # [gdl] in geodatalab.toml; "" runtime = auto
RUNTIMES = {"": "auto — podman if installed, else docker", "podman": "Podman", "docker": "Docker"}
PIXI_CONFIG = Path(".pixi") / "config.toml"     # relative to a pixi project folder


class GdlError(Exception):
    """A user-facing error (printed without a traceback)."""


@dataclass
class DataDir:
    name: str
    path: str
    ro: bool = False


@dataclass
class Workbench:
    """One fully resolved workbench (default + overrides): a Jupyter workbench,
    or a service container made from a template (kind = "service")."""
    name: str = "default"
    kind: str = "workbench"        # workbench | service
    template: str = ""             # service: templates/<template>.toml
    image: str = ""                # service: the image to run
    shm_size: str = ""             # container /dev/shm size, e.g. 2g
    env: dict[str, str] = field(default_factory=dict)   # extra container environment
    backend: str = "container"
    profile: str = "lab"
    frontend: str = "jupyterlab"   # jupyterlab | marimo | none (FRONTENDS)
    port: int = 8888
    workspace: str = ""
    open: str = ""
    image_tag: str = ""
    memory: str = ""
    memory_reserve: str = ""
    cpus: str = ""
    app_profile: str = ""          # GUI apps: "" = your normal QGIS/GRASS settings, "own" = per workbench
    storage: str = ""              # service: a folder of yours for its data ("" = a named volume)
    on_quit: str = ""              # "stop" = stopped when the manager (TUI) quits; "" = keeps running
    grass_from: str = ""           # QGIS: the workbench whose GRASS its Processing tools use ("" = none)
    data: list[DataDir] = field(default_factory=list)

    @property
    def is_service(self) -> bool:
        return self.kind == "service"

    @property
    def needs_port(self) -> bool:
        """Only a service or a front end (JupyterLab, marimo) listens; a GUI app or a shell doesn't."""
        return self.is_service or self.frontend != "none"

    @property
    def container_name(self) -> str:
        return "geodatalab" if self.name == "default" else f"geodatalab-{self.name}"

    @property
    def state_dir(self) -> Path:
        return STATE_ROOT / self.name

    @property
    def env_name(self) -> str:  # pixi environment: r+julia -> r-julia
        return re.sub(r"[^a-z0-9-]", "-", self.profile)


KEYS = [f.name for f in fields(Workbench) if f.name != "name"]


def settings_path() -> Path:
    return Path(os.environ.get("GDL_CONFIG", ROOT / "geodatalab.toml"))


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or settings_path()
        self.base: dict = {}
        self.workbenches: dict[str, dict] = {}
        self.gdl: dict = dict(GDL_KEYS)
        if self.path.exists():
            raw = tomllib.loads(self.path.read_text(encoding="utf-8"))
            old = raw.pop("instance", {})  # files written before v0.6 said [instance.<name>]
            self.workbenches = {n: _flat(d) for n, d in {**old, **raw.pop("workbench", {})}.items()}
            self.gdl.update({k: v for k, v in raw.pop("gdl", {}).items() if k in GDL_KEYS})
            self.base = _flat(raw)

    @property
    def exists(self) -> bool:
        return self.path.exists()

    def names(self) -> list[str]:
        """Workbench names. 'default' is the top level of the file; it is gone
        only after being deleted (file exists, top level empty)."""
        has_default = bool(self.base) or not self.exists
        return (["default"] if has_default else []) + sorted(self.workbenches)

    def get(self, name: str = "default") -> Workbench:
        if name not in self.names():
            others = ", ".join(self.names()) or "none"
            raise GdlError(f"No workbench '{name}' (workbenches: {others}).")
        inst = self._resolve(name)
        if inst.is_service:
            inst.backend = "container"  # services are always containers
        elif os.environ.get("GDL_BACKEND"):  # one-off override, never saved
            inst.backend = os.environ["GDL_BACKEND"]
        if inst.backend not in BACKENDS:
            raise GdlError(f"Unknown backend '{inst.backend}' (valid: {', '.join(BACKENDS)})")
        return inst

    def _resolve(self, name: str) -> Workbench:
        """Top-level values + the workbench's overrides (no existence check)."""
        merged = {**self.base, **(self.workbenches.get(name, {}) if name != "default" else {})}
        inst = Workbench(name=name)
        for k, v in merged.items():
            if k == "data":
                inst.data = [DataDir(d["name"], d["path"], bool(d.get("ro", False))) for d in v]
            elif k == "mode" and "frontend" not in merged:  # settings from before front ends
                inst.frontend = _OLD_MODES.get(v, "jupyterlab")
            elif k in KEYS:
                setattr(inst, k, int(v) if k == "port" else v)
        return inst

    def set_gdl(self, **changes) -> None:
        """Change settings of gdl itself ([gdl]) and save."""
        for k, v in changes.items():
            if k not in GDL_KEYS:
                raise KeyError(k)
            self.gdl[k] = v
        self.save()

    def update(self, inst: Workbench, **changes) -> Workbench:
        """Apply changes to a workbench and save. Named workbenches keep only
        the keys that differ from the default (and always their port)."""
        for k in changes:
            if k not in KEYS:
                raise KeyError(k)
        saved = self._resolve(inst.name) if self.exists and inst.name in self.names() else None
        for k, v in changes.items():
            setattr(inst, k, v)
        if not inst.is_service and inst.frontend not in workbench_frontends(inst):
            inst.frontend = workbench_frontends(inst)[0]  # e.g. switched to minimal: no JupyterLab there
        if not inst.needs_port:
            inst.port = 0                                # nothing listens: no port kept
        elif not inst.port:
            inst.port = self.free_port(exclude=inst.name)  # got a front end: now it needs one
        self._store(inst)
        self.save()
        from . import journal
        journal.settings_changed(inst, saved)  # History: what this save changed
        return inst

    def _store(self, inst: Workbench) -> None:
        values = {k: _plain(getattr(inst, k)) for k in KEYS}
        if inst.name == "default":
            self.base = {k: v for k, v in values.items() if v not in ("", [], {})}
            return
        base = self._resolve("default")
        self.workbenches[inst.name] = {
            k: v for k, v in values.items()
            if (k == "port" and v) or (k != "port" and v != _plain(getattr(base, k)))
        }

    def new_workbench(self, name: str, template: str = "", variant: str = "", version: str = "",
                     storage: str = "") -> Workbench:
        """A new workbench, or a service made from `template` (image `variant`, `version`;
        data in the folder `storage`, else a named volume). A folder that already holds this
        template's data (its marker) brings its credentials along."""
        if not WORKBENCH_RE.match(name):
            raise GdlError("Workbench names: lowercase letters, digits and '-'.")
        if self.exists and name in self.names():  # before the file exists, nothing is taken
            raise GdlError(f"Workbench '{name}' already exists.")
        inst = self._resolve(name) if name != "default" else Workbench()
        inst.name = name
        if template:
            from .templates import get as get_template
            t = get_template(template)
            if variant and variant not in t.images:
                raise GdlError(f"Template '{template}' has no image variant '{variant}'.")
            inst.kind, inst.template, inst.backend = "service", template, "container"
            inst.image = t.image_for(variant, version)
            inst.shm_size = t.shm_size
            inst.env = {**t.env, **{k: secrets.token_urlsafe(18) for k in t.secrets}}
            if storage.strip():
                from .templates import folder_state, read_marker
                kind, msg = folder_state(storage, template, inst.image)
                if kind in ("mismatch", "foreign"):
                    raise GdlError(msg)
                inst.storage = str(Path(storage).expanduser().resolve())
                inst.env.update((read_marker(storage) or {}).get("env", {}))  # the database's own credentials
            inst.port = self.free_port(exclude=name, start=t.port)
        else:  # a workbench, even if the default workbench is a service
            inst.kind, inst.template, inst.image, inst.env = "workbench", "", "", {}
            if inst.backend not in BACKENDS:
                inst.backend = "container"
            inst.port = self.free_port(exclude=name)
        if name == "default":
            self.base = {}
        self._store(inst)
        self.save()
        from . import journal
        journal.add(inst, "created", "Created", [f"service {inst.template} ({inst.image})" if template
                                                 else f"{inst.backend}, profile {inst.profile}"])
        return self.get(name)

    def remove_workbench(self, name: str) -> None:
        """Forget a workbench. Deleting 'default' first writes the values the
        other workbenches inherited from it into their own tables."""
        if name == "default":
            plain = Workbench()
            for n in self.workbenches:
                inst = self._resolve(n)
                self.workbenches[n] = {k: _plain(getattr(inst, k)) for k in KEYS
                                     if k == "port" or _plain(getattr(inst, k)) != _plain(getattr(plain, k))}
            self.base = {}
        else:
            self.workbenches.pop(name, None)
        self.save()

    def rename_workbench(self, old: str, new: str) -> None:
        """Give a workbench another name, settings unchanged. Renaming 'default' turns it
        into a named workbench (the others keep the values they inherited)."""
        inst = self._resolve(old)  # not get(): a one-off GDL_BACKEND must not be saved
        if old == "default":
            self.remove_workbench("default")
        else:
            self.workbenches.pop(old, None)
        inst.name = new
        self._store(inst)
        self.save()

    def free_port(self, exclude: str = "", start: int = 8888) -> int:
        used = {i.port for n in (self.names() if self.exists else []) if n != exclude
                and (i := self.get(n)).needs_port}
        p = start
        while p in used or port_open(p):
            p += 1
        return p

    def save(self) -> None:
        doc = _nest(self.base)
        gdl = {k: v for k, v in self.gdl.items() if v != GDL_KEYS[k]}
        if gdl:
            doc["gdl"] = gdl
        if self.workbenches:
            doc["workbench"] = {n: _nest(d) for n, d in sorted(self.workbenches.items())}
        header = "# geodatalab settings — edited by `pixi run gdl` or by hand. Not committed.\n"
        self.path.write_text(header + tomli_w.dumps(doc), encoding="utf-8")


def _plain(v):
    if isinstance(v, list):
        return [{"name": d.name, "path": d.path, **({"ro": True} if d.ro else {})} for d in v]
    return v


def _flat(d: dict) -> dict:
    """[limits] table -> top-level keys."""
    d = dict(d)
    d.update(d.pop("limits", {}))
    return d


def _nest(d: dict) -> dict:
    out = {k: v for k, v in d.items() if k not in LIMIT_KEYS and k != "data"}
    limits = {k: d[k] for k in LIMIT_KEYS if k in d}
    if limits:
        out["limits"] = limits
    if "data" in d:
        out["data"] = d["data"]
    return out


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def check_data_name(name: str, existing: list[DataDir]) -> None:
    if not DATA_RE.match(name) or name == "dirs":
        raise GdlError(f"Invalid data folder name '{name}': lowercase letters, digits, - and _.")
    if any(d.name == name for d in existing):
        raise GdlError(f"Data folder '{name}' already exists.")


# ── Where pixi puts environments (pixi's `detached-environments`) ──────────────

def pixi_env_location(project: Path = ROOT) -> str:
    """'' = inside the project (.pixi/envs), 'cache' = pixi's cache folder, else a folder."""
    cfg = project / PIXI_CONFIG
    try:
        v = tomllib.loads(cfg.read_text(encoding="utf-8")).get("detached-environments", False)
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return "cache" if v is True else (v if isinstance(v, str) else "")


def write_pixi_env_location(value: str, project: Path = ROOT) -> None:
    """Set (or clear, for '') detached-environments in a project's .pixi/config.toml,
    keeping its other keys."""
    cfg = project / PIXI_CONFIG
    try:
        doc = tomllib.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        doc = {}
    if value:
        doc["detached-environments"] = True if value == "cache" else value
    else:
        doc.pop("detached-environments", None)
    if doc:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(tomli_w.dumps(doc), encoding="utf-8")
    else:
        cfg.unlink(missing_ok=True)


def noexec(path: Path) -> bool:
    """True if programs can't run from `path` (a noexec mount). Linux only; False elsewhere."""
    path = Path(path)
    while not path.exists() and path != path.parent:
        path = path.parent
    try:
        return bool(os.statvfs(path).f_flag & getattr(os, "ST_NOEXEC", 0))
    except (OSError, AttributeError):
        return False


# ── Legacy .geodatalab (sourced shell file) → geodatalab.toml ─────────────────

_LEGACY = {
    "BACKEND": "backend", "WORKSPACE": "workspace", "PROFILE": "profile",
    "GDL_MODE": "frontend", "GDL_PORT": "port", "IMAGE_TAG": "image_tag",
    "GDL_OPEN": "open", "GDL_MEMORY": "memory", "GDL_MEMORY_RESERVE": "memory_reserve",
    "GDL_CPUS": "cpus",
}


def parse_legacy(text: str) -> dict:
    out: dict = {}
    for line in text.splitlines():
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError:
            continue
        if not tokens or "=" not in tokens[0]:
            continue
        key, _, value = tokens[0].partition("=")
        if key == "GDL_DATA_DIRS":
            data = []
            for entry in tokens[1:]:
                if entry == ")" or "=" not in entry:
                    continue
                name, _, path = entry.partition("=")
                ro = path.endswith(":ro")
                data.append({"name": name, "path": path[:-3] if ro else path, **({"ro": True} if ro else {})})
            out["data"] = data
        elif key in _LEGACY:
            k = _LEGACY[key]
            if k == "port":
                value = int(value or 8888)
            elif k == "frontend":
                value = _OLD_MODES.get(value, "jupyterlab")
            elif k == "backend" and value == "mamba":
                value = "pixi"
            if value != "":
                out[k] = value
    return out


def migrate_legacy(root: Path = ROOT, target: Path | None = None) -> bool:
    """Convert .geodatalab + .geodatalab.d/* once; keep the originals as .bak.

    Only into the checkout's own geodatalab.toml: with GDL_CONFIG pointing elsewhere the
    legacy files belong to this checkout, not to that file, so they are left alone."""
    if target is None:
        if os.environ.get("GDL_CONFIG"):
            return False
        target = root / "geodatalab.toml"
    legacy, legacy_dir = root / ".geodatalab", root / ".geodatalab.d"
    if target.exists() or not (legacy.is_file() or legacy_dir.is_dir()):
        return False
    s = Settings(target)
    if legacy.is_file():
        s.base = parse_legacy(legacy.read_text(encoding="utf-8"))
    if legacy_dir.is_dir():
        for f in sorted(legacy_dir.iterdir()):
            if f.is_file() and WORKBENCH_RE.match(f.name):
                s.workbenches[f.name] = parse_legacy(f.read_text(encoding="utf-8"))
    s.save()
    if legacy.is_file():
        legacy.rename(legacy.with_name(".geodatalab.bak"))
    if legacy_dir.is_dir():
        legacy_dir.rename(legacy_dir.with_name(".geodatalab.d.bak"))
    return True
