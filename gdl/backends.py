"""Backends: what start/stop/build/... mean for the container and pixi backends.

Every long operation takes `out`, a callable that receives output lines, so the
same code prints to the terminal (CLI) or streams into the TUI log panel.
User-facing failures raise GdlError. Backends never prompt; callers confirm.
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import platform
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from datetime import date
from pathlib import Path
from typing import Callable

from . import config
from .config import (DUCKDB_INSTALL, FRONTENDS, GDL_PYTHON, GTK_CACHES, IJULIA_INSTALL, R_INSTALL, ROOT, SHARED_PROFILES, STATE_ROOT, GdlError,
                     Workbench, Settings, container_missing, host_platform, noexec, pixi_env_location, pixi_platforms,
                     gtk_caches_missing, wants_linked_grass, lock_package_count, port_open, workbench_apps, workbench_field, workbench_frontends, workbench_has, own_env_profile,
                     profile_has, profile_info, write_pixi_env_location)
from .render import NETWORK, build_root, gdl_env, image, service_url, service_urls, write_fragment

Out = Callable[[str], None]


def gen():
    """envs/pixi/gen_pixi.py: pixi.toml + requirements/<profile>.txt/.system from requirements/profiles.toml."""
    spec = importlib.util.spec_from_file_location("gen_pixi", ROOT / "envs" / "pixi" / "gen_pixi.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
WIN = sys.platform == "win32"


# ── Progress (the TUI's bar / the CLI's lines) ─────────────────────────────────
# One operation runs at a time, so one hook: progress_hook(done, total, what);
# total 0 = no measure (e.g. pixi solving), done == total = finished.
progress_hook: Callable[[int, int, str], None] | None = None


def progress(done: int, total: int, what: str) -> None:
    if progress_hook:
        try:
            progress_hook(done, total, what)
        except Exception:  # a display problem must never break a build
            pass


_STEP = re.compile(r"(?:STEP\s+|\[(?:[\w.-]+\s+)?)(\d+)/(\d+)")  # podman "STEP 5/30", docker "[stage 5/30]"


def stepping(out: Out, what: str) -> Out:
    """`out` that also reports container build steps as progress."""
    def wrapped(line: str) -> None:
        if m := _STEP.search(line):
            progress(int(m.group(1)), int(m.group(2)), what)
        out(line)
    return wrapped


# ── GPU access for GUI apps (Linux) ────────────────────────────────────────────

RUSTICL_DRIVERS = {"amdgpu": "radeonsi", "i915": "iris", "xe": "iris"}  # kernel driver -> Mesa OpenCL driver


def host_gpu_env(env: dict) -> dict:
    """Let an app from a conda env use the system's Mesa driver (OpenGL and OpenCL): the system
    Mesa needs the system's libdrm, but the env's older copy wins inside the env ("Could not
    initialize GLX", "undefined symbol: amdgpu_va_manager_query_sw_info"). Variables already set win."""
    add: dict[str, str] = {}
    listing = capture(["ldconfig", "-p"]) or capture(["/sbin/ldconfig", "-p"])
    libs = []
    for name in ("libdrm.so.2", "libdrm_amdgpu.so.1"):
        m = re.search(rf"^\s*{re.escape(name)} \((?:[^)]*x86-64[^)]*|[^)]*)\) => (\S+)$", listing, re.M)
        if m and Path(m.group(1)).exists():
            libs.append(m.group(1))
    if libs:
        add["LD_PRELOAD"] = ":".join(libs + [p for p in env.get("LD_PRELOAD", "").split(":") if p])
    if "OCL_ICD_VENDORS" not in env and Path("/etc/OpenCL/vendors").is_dir():
        add["OCL_ICD_VENDORS"] = "/etc/OpenCL/vendors"  # the env's loader only looks inside the env
    if "RUSTICL_ENABLE" not in env:  # Mesa's OpenCL shows no GPU until told which drivers to use
        drivers = {RUSTICL_DRIVERS[d.resolve().name] for d in Path("/sys/class/drm").glob("card*/device/driver")
                   if d.resolve().name in RUSTICL_DRIVERS}
        if drivers:
            add["RUSTICL_ENABLE"] = ",".join(sorted(drivers))
    return add


# ── Process helpers ────────────────────────────────────────────────────────────

def run(argv: list[str], out: Out, env: dict | None = None, cwd: Path = ROOT) -> None:
    """Run a command, streaming its output lines to `out`. Raise on failure."""
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                errors="replace", env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise GdlError(f"Command not found: {argv[0]}") from None
    for line in proc.stdout:
        out(line.rstrip("\n"))
    if proc.wait():
        raise GdlError(f"`{' '.join(argv[:3])} ...` failed (exit {proc.returncode})")


def capture(argv: list[str], env: dict | None = None) -> str:
    """stdout of a command, or '' if it fails or is missing."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace", env=env, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def spawn_detached(argv: list[str], env: dict, cwd: Path, log: Path) -> int:
    with open(log, "wb") as f:
        kw = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
              if WIN else {"start_new_session": True})
        return subprocess.Popen(argv, env=env, cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, **kw).pid


def alive(pid: int) -> bool:
    if WIN:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid:  # our own child that exited: reap it
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def kill_tree(pid: int) -> None:
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        return
    for sig, wait in ((signal.SIGTERM, 10.0), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(pid, sig)  # started with start_new_session: pgid == pid
        except ProcessLookupError:
            return
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if not alive(pid):
                return
            time.sleep(0.25)


def follow_file(path: Path, out: Out, stop: threading.Event, lines: int = 200) -> None:
    if not path.exists():
        out("No log yet — it appears when the workbench starts.")
        while not path.exists():
            if stop.wait(1):
                return
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f.readlines()[-lines:]:
            out(line.rstrip("\n"))
        while not stop.is_set():
            line = f.readline()
            if line:
                out(line.rstrip("\n"))
            else:
                time.sleep(0.5)


def ensure_workspace(inst: Workbench, out: Out) -> None:
    if not inst.workspace:
        raise GdlError("No workspace set. Set it in the TUI (Settings) or in geodatalab.toml.")
    ws = Path(inst.workspace)
    if not ws.is_dir():
        ws.mkdir(parents=True)
        out(f"Created workspace: {ws}")


# ── Base ───────────────────────────────────────────────────────────────────────

class Backend:
    def __init__(self, settings: Settings, inst: Workbench):
        self.settings, self.inst = settings, inst

    def label(self) -> str: ...
    def is_running(self) -> bool: ...
    def installed(self) -> bool: ...  # built: env installed / image present
    def apps_running(self) -> list[str]: return []  # GUI apps: pixi env only
    def app_versions(self) -> dict[str, str]: return {}
    def app_updates(self) -> dict[str, str]: return {}
    def in_menu(self) -> bool: return False
    def remove_from_menu(self, out: Out) -> None: return None

    def launch(self, out: Out, label: str | None = None) -> None:
        raise GdlError("GUI apps (QGIS, GRASS GIS): pixi env only.")
    def health(self) -> str: ...
    def start(self, out: Out) -> None: ...
    def stop(self, out: Out) -> None: ...
    def build(self, out: Out, profile: str | None = None, no_cache: bool = False) -> None: ...
    def lock(self, out: Out, profiles: list[str] | None = None, repo: bool = False) -> None: ...
    def logs(self, out: Out, stop: threading.Event) -> None: ...
    def shell(self) -> tuple[list[str], dict | None, Path]: ...
    def exec_cmd(self, argv: list[str]) -> tuple[list[str], dict | None, Path]: ...
    def token(self) -> str: ...

    def exec(self, argv: list[str]) -> int:
        """Run argv inside the workbench like its Shell (workspace, data/<name>, GDL_*), stdin and
        output passed through, no TTY needed; returns the command's exit code."""
        if not argv:
            raise GdlError("Nothing to run. Usage: gdl -w NAME exec -- COMMAND [ARGS...]")
        cmd, env, cwd = self.exec_cmd(argv)
        try:
            return subprocess.call(cmd, env=env, cwd=cwd)
        except FileNotFoundError as e:
            raise GdlError(f"Can't run {cmd[0]}: {e}") from None
    def status(self) -> list[str]: ...
    def clean(self, out: Out, images: bool = False) -> None: ...

    def update(self, out: Out) -> None:
        was = self.is_running()
        if was:
            self.stop(out)
        self.lock(out, [self.inst.profile])
        self.build(out, no_cache=True)
        if was:
            self.start(out)

    def url(self) -> str:
        if self.inst.frontend == "none":
            return ""
        token = os.environ["JUPYTER_TOKEN"] if "JUPYTER_TOKEN" in os.environ else self.token()
        if self.inst.frontend == "marimo":
            base, param = f"http://localhost:{self.inst.port}/", "access_token"
        else:
            base, param = f"http://localhost:{self.inst.port}/lab", "token"
        return f"{base}?{param}={token}" if token else base

    def check_frontend(self) -> None:
        """The workbench's front end must be one its profile has packages for."""
        if not self.inst.is_service and self.inst.frontend not in workbench_frontends(self.inst):
            have = ", ".join(workbench_frontends(self.inst))
            raise GdlError(f"Workbench '{self.inst.name}' has no {FRONTENDS.get(self.inst.frontend, self.inst.frontend)}"
                           f" (it offers: {have}). Pick another front end in Settings.")

    def restart(self, out: Out) -> None:
        if self.is_running():
            self.stop(out)
        self.start(out)


# ── Container (Podman preferred, Docker fallback) ──────────────────────────────

_RUNTIME: tuple[str, list[str]] | None = None


def reset_runtime() -> None:
    """Forget the detected runtime (after the runtime setting changed)."""
    global _RUNTIME
    _RUNTIME = None


def detect_runtime() -> tuple[str, list[str]]:
    global _RUNTIME
    if _RUNTIME:
        return _RUNTIME
    # GDL_RUNTIME (one-off) > [gdl] runtime in geodatalab.toml > podman, then docker
    wanted = os.environ.get("GDL_RUNTIME") or Settings().gdl.get("runtime", "")
    for rt in ([wanted] if wanted else ["podman", "docker"]):
        if not shutil.which(rt):
            continue
        if capture([rt, "compose", "version"]):
            _RUNTIME = (rt, [rt, "compose"])
        elif shutil.which(f"{rt}-compose"):
            _RUNTIME = (rt, [f"{rt}-compose"])
        else:
            raise GdlError(f"{rt} found but no compose. Install {rt}-compose or the compose plugin.")
        return _RUNTIME
    raise GdlError("No container runtime found. Install Podman or Docker, or use the pixi backend.")


class Container(Backend):
    LABEL = "io.geodatalab.checkout"

    @property
    def rt(self) -> str:
        return detect_runtime()[0]

    @property
    def template(self):
        from .templates import get
        return get(self.inst.template)

    def compose(self, *args: str, inst: Workbench | None = None) -> tuple[list[str], dict]:
        """A workbench is compose.yml + its fragment; a service is its fragment alone."""
        inst = inst or self.inst
        frag = write_fragment(inst, None if inst.is_service else service_urls(self.settings, internal=True))
        env = {**os.environ, "PROFILE": inst.profile, "GDL_TAG": inst.image_tag or "latest",
               # nothing listens (front end none): empty = a random local port, so two such never collide
               "GDL_PORT": str(inst.port) if inst.needs_port else "", "GDL_FRONTEND": inst.frontend}
        files = [] if inst.is_service else ["-f", str(ROOT / "compose.yml")]
        argv = [*detect_runtime()[1], "-p", inst.container_name, *files, "-f", str(frag), *args]
        return argv, env

    def ensure_network(self, out: Out = lambda _: None) -> None:
        """The shared network every geodatalab container joins (Docker or Podman)."""
        if subprocess.run([self.rt, "network", "inspect", NETWORK], capture_output=True).returncode:
            run([self.rt, "network", "create", NETWORK], out)
            out(f"Created network '{NETWORK}' (workbenches reach each other by name).")

    def _run_compose(self, out: Out, *args: str, inst: Workbench | None = None) -> None:
        argv, env = self.compose(*args, inst=inst)
        run(argv, out, env=env)

    def _inspect(self, fmt: str, *opts: str) -> str:
        return capture([self.rt, "inspect", *opts, "-f", fmt, self.inst.container_name])

    def _owner(self) -> str | None:
        """Checkout that created the container; None if no container exists."""
        if not capture([self.rt, "inspect", "-f", "{{.Id}}", self.inst.container_name]):
            return None
        return self._inspect(f'{{{{index .Config.Labels "{self.LABEL}"}}}}').replace("<no value>", "")

    def image_profile(self, img: str) -> str | None:
        """Profile a workbench image was built for (its GDL_PROFILE); None = no such image."""
        env = capture([self.rt, "image", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", img])
        if not env:
            return None
        return next((ln.split("=", 1)[1] for ln in env.splitlines() if ln.startswith("GDL_PROFILE=")), "")

    def installed(self) -> bool:
        """The image this workbench starts from exists (workbench: built for its profile)."""
        img = image(self.inst)
        if self.inst.is_service:
            return bool(capture([self.rt, "image", "inspect", "-f", "{{.Id}}", img]))
        have = self.image_profile(img)
        return have is not None and have in (self.inst.profile, "")

    def _guard_foreign(self) -> None:
        owner = self._owner()
        if owner is not None and owner != str(ROOT):
            raise GdlError(f"A container named '{self.inst.container_name}' already exists and belongs to "
                           f"{owner or 'another (older) geodatalab checkout'}. Use a separate workbench here.")

    def label(self) -> str:
        return image(self.inst)

    def is_running(self) -> bool:
        try:
            return self._inspect("{{.State.Running}}") == "true" and self._owner() == str(ROOT)
        except GdlError:
            return False

    def health(self) -> str:
        """healthy | unhealthy | starting | "" (running, but no health check)."""
        if not self.is_running():
            return ""
        status = self._inspect("{{.State.Health.Status}}")
        if self.rt == "podman" and status == "starting":
            # Podman runs health checks from systemd timers; without systemd they
            # never run on their own, so run one now (it also updates the status).
            ok = subprocess.run(["podman", "healthcheck", "run", self.inst.container_name],
                                capture_output=True).returncode == 0
            status = "healthy" if ok else status
        return status

    def build(self, out, profile=None, no_cache=False):
        if self.inst.is_service:  # nothing to build: fetch the image
            out(f"Pulling {self.inst.image} ...")
            self._run_compose(out, "pull")
            return
        profile = profile or self.inst.profile
        if why := container_missing(profile):
            raise GdlError(f"Profile '{profile}' can't be built as an image yet. {' '.join(why)}")
        tag = f"{date.today():%Y.%m}-{profile}"
        if not (ROOT / "requirements" / "locks" / f"{profile}.lock").exists():
            out(f"No lock file for '{profile}' — the build resolves the latest versions.")
        out(f"Building geodatalab:{tag} ...")
        target = dataclasses.replace(self.inst, profile=profile, image_tag=tag)
        self._run_compose(stepping(out, f"Building image {tag}"), "build", *(["--no-cache"] if no_cache else []),
                          inst=target)
        if subprocess.run([self.rt, "tag", f"geodatalab:{tag}", "geodatalab:latest"],
                          capture_output=True).returncode == 0:
            out("Tagged as geodatalab:latest")
        # the workbench keeps its own tag: a later build of the profile (by another workbench,
        # or the same month's tag replaced) doesn't change the image it starts from
        own = workbench_tag(self.inst)
        if subprocess.run([self.rt, "tag", f"geodatalab:{tag}", f"geodatalab:{own}"],
                          capture_output=True).returncode == 0:
            self.settings.update(self.inst, profile=profile, image_tag=own)
            out(f"Build complete: geodatalab:{tag}, kept for '{self.inst.name}' as geodatalab:{own}")
        else:
            self.settings.update(self.inst, profile=profile, image_tag=tag)
            out(f"Build complete: geodatalab:{tag}")
        from .selfupdate import built
        built(self.inst.name)  # no longer "needs Build" after a geodatalab update
        lock = ROOT / "requirements" / "locks" / f"{profile}.lock"  # History: the packages this image has
        if lock.exists():
            self.inst.state_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(lock, self.inst.state_dir / "image.lock")

    def lock(self, out, profiles=None, repo=False):  # images: the profile's uv lock (per profile)
        profiles = profiles or [self.inst.profile]
        if self.inst.is_service:
            raise GdlError("A service has nothing to lock. Update (u) pulls a newer image.")
        m = platform.machine().lower()  # x86_64 / aarch64 / arm64 (macOS) / amd64 (Windows)
        plat = f"{ {'amd64': 'x86_64', 'arm64': 'aarch64'}.get(m, m)}-manylinux_2_28"
        gen().main([])  # requirements/<profile>.txt from profiles.toml
        (ROOT / "requirements" / "locks").mkdir(parents=True, exist_ok=True)
        for p in profiles:
            if why := container_missing(p):
                raise GdlError(f"Profile '{p}' has no image to lock. {' '.join(why)}")
            out(f"Locking {p} [python {GDL_PYTHON}, {plat}] ...")
            # --upgrade: without it uv keeps the versions already in the lock it writes over
            args = ["pip", "compile", "--quiet", "--upgrade", f"requirements/{p}.txt", "requirements/build.txt",
                    "-c", "requirements/image-constraints.txt",
                    "--python-version", GDL_PYTHON, "--python-platform", plat,
                    "--custom-compile-command", f"pixi run lock {p}", "-o", f"requirements/locks/{p}.lock"]
            if shutil.which("uv"):
                run(["uv", *args], out)
            else:  # official uv image: nothing to install on the host
                user = ["--user", f"{os.getuid()}:{os.getgid()}"] if self.rt == "docker" and not WIN else []
                (STATE_ROOT / "uv-cache").mkdir(parents=True, exist_ok=True)
                run([self.rt, "run", "--rm", *user, "-v", f"{ROOT}:/src", "--security-opt", "label=disable",
                     "-w", "/src", "-e", "UV_CACHE_DIR=/src/.gdl/uv-cache",
                     f"ghcr.io/astral-sh/uv:python{GDL_PYTHON}-trixie-slim", "uv", *args], out)
            out(f"Wrote requirements/locks/{p}.lock — rebuild to apply.")

    def start(self, out):
        if not self.inst.is_service:
            ensure_workspace(self.inst, out)
        if self.is_running():
            out("Already running.")
            return
        self._guard_foreign()
        missing = [d for d in self.inst.data if not Path(d.path).is_dir()]
        if missing:
            raise GdlError("Data folder(s) missing: " + ", ".join(f"{d.name} ({d.path})" for d in missing))
        self.ensure_network(out)
        if self.inst.is_service:
            if self.inst.storage:
                from .templates import prepare_folder
                out(f"Database folder: {prepare_folder(self.inst, self.template)}")
            out(f"Starting [{self.inst.image}, port {self.inst.port}] ...")
            self._run_compose(out, "up", "-d")  # pulls the image if needed
            self._wait(out)
            out(f"From this machine:  {service_url(self.inst)}")
            out(f"From containers:    {service_url(self.inst, internal=True)}")
            return
        img, want = image(self.inst), self.inst.profile
        have = self.image_profile(img)
        if have is None and img != "geodatalab:latest" and self.image_profile("geodatalab:latest") in (want, ""):
            out(f"Image {img} not found — using geodatalab:latest (also '{want}')")
            self.inst = dataclasses.replace(self.inst, image_tag="")
        elif have is None:
            raise GdlError(f"No '{want}' image yet ({img}). Build it first.")
        elif have not in (want, ""):
            raise GdlError(f"{img} is the '{have}' image, but this workbench is '{want}'. Build it first.")
        self.check_frontend()
        out(f"Starting [{image(self.inst)}, front end {self.inst.frontend}, port {self.inst.port}] ...")
        self._run_compose(out, "up", "-d")
        self._wait(out)

    def _wait(self, out):
        checked = (self.template.health if self.inst.is_service else self.inst.frontend != "none")
        for _ in range(45):
            h = self.health() if checked else ("healthy" if self.is_running() else "")
            if h == "healthy" or (h == "" and self.is_running() and not checked):
                out("Ready.")
                return
            if h == "unhealthy":
                raise GdlError("Container is unhealthy — check the logs.")
            time.sleep(2)
        out("Still starting — check the logs.")

    def stop(self, out):
        self._guard_foreign()
        self._run_compose(out, "stop")
        out("Stopped.")

    def logs(self, out, stop):
        proc = subprocess.Popen([self.rt, "logs", "-f", "--tail", "200", self.inst.container_name],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        threading.Thread(target=lambda: (stop.wait(), proc.terminate()), daemon=True).start()
        for line in proc.stdout:
            out(line.rstrip("\n"))
        proc.wait()

    def shell(self):
        if not self.is_running():
            raise GdlError("Not running. Start it first.")
        if self.inst.is_service:
            t = self.template
            cmd = [t.fill(a, self.inst.env) for a in t.shell]
        else:
            cmd = ["bash"]
        return [self.rt, "exec", "-it", self.inst.container_name, *cmd], None, ROOT

    def exec_cmd(self, argv):
        self._guard_foreign()
        if not self.is_running():
            hint = "" if self.inst.is_service else " (front end none keeps it running without a server)"
            raise GdlError(f"'{self.inst.name}' is not running. Start it first: gdl -w {self.inst.name} start{hint}")
        tty = ["-t"] if sys.stdin.isatty() and sys.stdout.isatty() else []  # an interactive python/R prompt works
        where = [] if self.inst.is_service else ["-w", "/gdl/workspace"]   # GDL_* come with the container
        return [self.rt, "exec", "-i", *tty, *where, self.inst.container_name, *argv], None, ROOT

    def url(self):
        return service_url(self.inst) if self.inst.is_service else super().url()

    def update(self, out):
        if not self.inst.is_service:
            return super().update(out)
        self.build(out)  # pull
        if self.is_running():
            self.ensure_network(out)
            self._run_compose(out, "up", "-d")  # recreate on the new image, data volume kept
            self._wait(out)

    def token(self):
        if not self.is_running() or self.inst.is_service:
            return ""
        logs = subprocess.run([self.rt, "logs", self.inst.container_name], capture_output=True,
                              text=True, errors="replace")
        found = re.findall(r"token=([a-f0-9]+)", logs.stdout + logs.stderr)
        return found[-1] if found else ""

    def images(self) -> list[str]:
        return capture([self.rt, "images", "--filter", "reference=geodatalab",
                        "--format", "{{.Tag}}  {{.Size}}  ({{.CreatedSince}})"]).splitlines()

    def status(self):
        rt, comp = detect_runtime()
        lines = [f"Runtime:  {rt} ({' '.join(comp)})", f"Image:    {image(self.inst)}"]
        if self.is_running():
            lines.append(f"Started:  {self._inspect('{{.State.StartedAt}}')}")
        if self.inst.is_service:
            t = self.template
            lines += [f"Network:  {NETWORK}  (other containers: {service_url(self.inst, internal=True)})"]
            if t.volume:
                lines.append(f"Volume:   {self.inst.container_name}-data → {t.volume}")
            return lines
        return lines + ["Images:", *(f"  {i}" for i in self.images() or ["none built yet"])]

    def clean(self, out, images=False):
        self._guard_foreign()
        argv, env = self.compose("down", "--volumes")
        subprocess.run(argv, env=env, capture_output=True)
        out("Container removed.")
        if images:
            ids = sorted(set(capture([self.rt, "images", "--filter", "reference=geodatalab",
                                      "--format", "{{.ID}}"]).split()))
            if ids:
                run([self.rt, "rmi", "--force", *ids], out)
            self.settings.update(self.inst, image_tag="")
            out("Images removed.")


# ── pixi (conda-forge env, Jupyter as a host process) ──────────────────────────

def workbench_tag(inst: Workbench) -> str:
    """The image tag a container workbench keeps after its builds: its own, not the profile's."""
    return f"i-{inst.name}"


def same_env(a: str, b: str) -> bool:
    """Two pixi manifests ask for the same packages (names, comments, [tool] aside)."""
    import tomllib

    def key(text: str) -> dict:
        try:
            d = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return {"bad": text}
        d.pop("tool", None)
        d.get("workspace", {}).pop("name", None)
        return d
    return key(a) == key(b)


class Pixi(Backend):
    MANIFEST = ROOT / "pixi.toml"
    LOCK = ROOT / "pixi.lock"
    keep_lock = False  # set by a snapshot restore: Build must not re-solve the own env

    @staticmethod
    def exe() -> str:
        exe = os.environ.get("PIXI_EXE") or shutil.which("pixi")
        if not exe:
            raise GdlError("pixi not found — install it from https://pixi.sh")
        return exe

    def px(self, sub: str, *args: str, manifest: Path | None = None) -> list[str]:
        return [self.exe(), sub, "--manifest-path", str(manifest or self.MANIFEST), *args]

    # A workbench runs on its profile's shared env (root pixi.toml, env = profile)
    # or on its own env project .gdl/<workbench>/env/ (env "default"), see recipe.py.
    @staticmethod
    def own_project(inst: Workbench) -> Path:
        return inst.state_dir / "env"

    def owns_env(self, inst: Workbench | None = None) -> bool:
        return (self.own_project(inst or self.inst) / "pixi.toml").exists()

    def project(self, inst: Workbench | None = None) -> tuple[Path, str]:
        """(manifest, environment name) the workbench runs on."""
        inst = inst or self.inst
        if self.owns_env(inst):
            return self.own_project(inst) / "pixi.toml", "default"
        return self.MANIFEST, inst.env_name

    @staticmethod
    def clean_env(extra: dict | None = None) -> dict:
        """Our environment minus the manager env's activation, so pixi
        activates the target environment cleanly."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PIXI_", "CONDA_"))}
        # the `gdl` command (install.sh) puts the checkout on PYTHONPATH for the manager only:
        # a workbench must not import our tests/ or tools/ instead of its own
        if "PYTHONPATH" in env:
            keep = [p for p in env["PYTHONPATH"].split(os.pathsep) if p and Path(p).resolve() != ROOT]
            if keep:
                env["PYTHONPATH"] = os.pathsep.join(keep)
            else:
                del env["PYTHONPATH"]
        return {**env, **(extra or {})}

    _prefixes: dict[str, dict[str, Path]] = {}  # manifest -> {env: prefix}, from `pixi info`

    @classmethod
    def env_prefixes(cls, manifest: Path) -> dict[str, Path]:
        """Where pixi puts each environment of a project — asked, not assumed, because
        `detached-environments` moves them out of <project>/.pixi/envs."""
        key = str(manifest)
        if key not in cls._prefixes:
            try:
                info = json.loads(capture([cls.exe(), "info", "--json", "--manifest-path", key],
                                          env=cls.clean_env()) or "{}")
                found = {e["name"]: Path(e["prefix"]) for e in info.get("environments_info", [])}
            except (GdlError, ValueError, KeyError, TypeError):
                found = {}
            if not found:  # pixi missing or failing: the default layout, not cached
                return {}
            cls._prefixes[key] = found
        return cls._prefixes[key]

    def prefix(self, inst: Workbench | None = None) -> Path:
        manifest, env = self.project(inst)
        return self.env_prefixes(manifest).get(env) or manifest.parent / ".pixi" / "envs" / env

    @classmethod
    def envs_dir(cls) -> Path:
        """The folder holding the shared (root project) environments."""
        p = cls.env_prefixes(cls.MANIFEST).get("default")
        return p.parent if p else cls.MANIFEST.parent / ".pixi" / "envs"

    # ── where environments live (pixi's detached-environments, see config.py) ──

    @staticmethod
    def location() -> str:
        """'' = in the checkout (.pixi/envs), 'cache' = pixi's cache folder, else a folder."""
        return pixi_env_location(ROOT)

    @classmethod
    def set_location(cls, settings: Settings, value: str, out: Out) -> None:
        """Move future pixi environments: write the setting to the checkout and to every
        own env project (nested projects don't inherit it). Nothing is copied: Build
        reinstalls from pixi's cache; the old envs become reclaimable in Free space."""
        value = value.strip()
        if value not in ("", "cache"):
            folder = Path(value).expanduser()
            if not folder.is_absolute():
                raise GdlError("Custom folder: give an absolute path.")
            value = str(folder)
        if value == cls.location():
            return
        target = ROOT if value == "" else Path(value) if value != "cache" else None
        if target is not None and noexec(target):
            raise GdlError(f"{target} is on a noexec drive — programs in pixi environments can't run there. "
                           "Choose pixi's cache folder or another folder.")
        insts = [settings.get(n) for n in (settings.names() if settings.exists else [])]
        pixi = [Pixi(settings, i) for i in insts if not i.is_service and i.backend == "pixi"]
        running = [b.inst.name for b in pixi if b.is_running()]
        if running:
            raise GdlError(f"Stop {', '.join(running)} first (they run from the current environments).")
        old = {cls.envs_dir()} | {b.prefix().parent for b in pixi if b.owns_env()}
        if value not in ("", "cache"):
            Path(value).mkdir(parents=True, exist_ok=True)
        write_pixi_env_location(value, ROOT)
        for b in pixi:
            if b.owns_env():
                write_pixi_env_location(value, cls.own_project(b.inst))
        cls._prefixes.clear()
        new = {cls.envs_dir()} | {b.prefix().parent for b in pixi if b.owns_env()}
        stale = config.STATE_ROOT / "old-pixi-envs"
        known = set(stale.read_text().splitlines()) if stale.exists() else set()
        known = sorted((known | {str(p) for p in old if p.exists()}) - {str(p) for p in new})
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("".join(f"{p}\n" for p in known))
        out(f"pixi environments now go to {cls.envs_dir()}.")
        if pixi:
            out("Build (b) each pixi workbench before starting it — quick, files come from pixi's cache.")
        out("The manager env moves too: the next `pixi run gdl` reinstalls it (about 200 MB).")
        if known:
            out("The old environments can go: GDL Tools → Free disk space.")

    def installed(self) -> bool:
        p = self.prefix()
        return (p / "python.exe").exists() if WIN else (p / "bin" / "python").exists()

    def _f(self, name: str) -> Path:
        return self.inst.state_dir / name

    def _pid(self) -> int | None:
        try:
            return int(self._f("jupyter.pid").read_text())
        except (OSError, ValueError):
            return None

    def label(self):
        return f"pixi:{self.inst.name} (own env)" if self.owns_env() else f"pixi:{self.inst.env_name}"

    def is_running(self):
        pid = self._pid()
        return bool(pid and alive(pid))

    def health(self):
        if not self.is_running():
            return ""
        return "healthy" if port_open(self.inst.port) else "starting"

    def _guard_env(self, profile: str) -> None:
        """Refuse to modify an env that another workbench's Jupyter runs from."""
        env = dataclasses.replace(self.inst, profile=profile).env_name
        for n in self.settings.names():
            other = self.settings.get(n)
            be = Pixi(self.settings, other)
            if other.backend == "pixi" and other.env_name == env and not be.owns_env() and be.is_running():
                raise GdlError(f"Workbench '{n}' is running from the '{env}' environment. Stop it first.")

    def lock(self, out, profiles=None, repo=False):
        """Re-solve this workbench's own env to the latest versions (its manifest first
        regenerated from today's profiles.toml). repo=True: the shared pixi.lock of the
        checkout instead (the versions new workbenches start from), for these profiles."""
        if not repo:
            return self._lock_own(out)
        gen().main([])
        profiles = [p for p in (profiles or [self.inst.profile]) if p in SHARED_PROFILES]
        if not profiles:
            raise GdlError("Nothing to lock in pixi.lock: GUI app profiles have only own envs.")
        if len(profiles) >= len(SHARED_PROFILES) or not self.LOCK.exists():
            out("Solving all environments → pixi.lock ...")
            progress(0, 0, "Solving all environments")
            # `pixi lock` keeps the versions an existing lock has; `update` moves them to the latest
            run(self.px("update" if self.LOCK.exists() else "lock"), out, env=self.clean_env())
        else:
            envs = [a for p in profiles for a in ("-e", dataclasses.replace(self.inst, profile=p).env_name)]
            out(f"Updating {', '.join(profiles)} in pixi.lock ...")
            run(self.px("update", *envs), out, env=self.clean_env())
        out("Wrote pixi.lock")

    def _lock_own(self, out) -> None:
        self._refuse_while_building()
        if not self.owns_env():
            gen().main([])
            if own_env_profile(self.inst.profile):  # GUI apps: their first own env is a solve anyway
                from .packages import solve_own
                solve_own(self.settings, self.inst, list(profile_info(self.inst.profile).get("bundles", [])), [], out)
                return
            self.adopt(out)
        manifest = self.own_project(self.inst) / "pixi.toml"
        want = self.wanted_manifest()
        if want and not same_env(want, manifest.read_text(encoding="utf-8")):
            manifest.write_text(want, encoding="utf-8")
            out("Its package list follows profiles.toml as it is now.")
        out(f"Re-solving the env of '{self.inst.name}' to the latest versions (only this workbench) ...")
        progress(0, 0, f"Solving the env of '{self.inst.name}'")
        run(self.px("update", manifest=manifest), out, env=self.clean_env())
        self._prefixes.pop(str(manifest), None)
        if self.installed():
            self._gtk_caches(out, self.inst)
        out("Wrote its pixi.lock")

    def adopt(self, out, inst: Workbench | None = None) -> None:
        """Give the workbench its own env project: a copy of its profile's env from the shared
        pixi.lock (same versions, no solve). From then on Lock/Update touch only it."""
        from .recipe import env_manifest, extract_lock, write_env_project
        inst = inst or self.inst
        if not self.LOCK.exists():
            raise GdlError("No pixi.lock in the checkout yet. Make it first: pixi run lock <profile>")
        write_env_project(inst, env_manifest(inst.env_name, inst.name),
                          extract_lock(self.LOCK.read_text(encoding="utf-8"), inst.env_name))
        out(f"'{inst.name}' gets its own lock: a copy of '{inst.env_name}' from pixi.lock (same versions).")

    def wanted_manifest(self, inst: Workbench | None = None) -> str | None:
        """The own manifest today's profiles.toml would give this workbench (None = can't
        tell: an env imported for a profile this checkout doesn't have)."""
        from .config import own_choice
        inst = inst or self.inst
        choice = own_choice(inst)
        try:
            if choice:
                from .packages import manifest
                return manifest(inst, choice["bundles"], choice["extras"])
            if inst.profile in SHARED_PROFILES:
                from .recipe import env_manifest
                return env_manifest(inst.env_name, inst.name)
        except GdlError:
            pass
        return None

    def _check_platform(self, inst: Workbench) -> None:
        """Clear error for a profile pixi.toml doesn't offer on this machine."""
        here = host_platform()
        path, env = self.project(inst)
        plats = pixi_platforms(inst.profile, path, env)
        if here not in plats:
            raise GdlError(f"Profile '{inst.profile}' is not available on pixi for {here} "
                           f"(only {', '.join(plats)}). Use the container backend or another profile.")

    def _building(self) -> int | None:
        """pid of a Build of this workbench still running (TUI or CLI), else None."""
        try:
            pid = int(self._f("building").read_text())
        except (OSError, ValueError):
            return None
        return pid if pid != os.getpid() and alive(pid) else None

    def _refuse_while_building(self) -> None:
        if pid := self._building():
            raise GdlError(f"'{self.inst.name}' is still being built (pid {pid}). Wait for the build to finish.")

    def build(self, out, profile=None, no_cache=False):
        self._refuse_while_building()
        self.inst.state_dir.mkdir(parents=True, exist_ok=True)
        self._f("building").write_text(str(os.getpid()))
        try:
            return self._build(out, profile, no_cache)
        finally:
            self._f("building").unlink(missing_ok=True)

    def _build(self, out, profile=None, no_cache=False):
        profile = profile or self.inst.profile
        if self.owns_env():
            origin = (self.own_project(self.inst) / "profile").read_text().strip() \
                if (self.own_project(self.inst) / "profile").exists() else profile
            if origin == profile:
                self._stale_note(out)
                return self._build_own(out)
            out(f"Profile changed ({origin} → {profile}): its own env goes.")
            shutil.rmtree(self.own_project(self.inst))
            self._prefixes.pop(str(self.own_project(self.inst) / "pixi.toml"), None)
        if own_env_profile(profile):  # GUI apps: always an own env, solved now
            from .packages import solve_own
            self.inst = self.settings.update(self.inst, profile=profile)
            self._guard_apps()
            solve_own(self.settings, self.inst, list(profile_info(profile).get("bundles", [])), [], out)
            return self._build_own(out)
        # every workbench has its own lock: the first Build copies its profile's env from pixi.lock
        self._check_platform(dataclasses.replace(self.inst, profile=profile))
        if profile_has(profile, "saga"):
            out("Note: SAGA GIS is not on conda-forge — use the container backend for SAGA.")
        if gen().main(["--check"]) or not self.LOCK.exists():
            out("pixi.toml is out of date with requirements/ — regenerating and re-locking it.")
            self.lock(out, [profile], repo=True)
        self.inst = self.settings.update(self.inst, profile=profile)
        self.adopt(out)
        self.inst = self.settings.update(self.inst)  # front end: what its env has
        return self._build_own(out)

    def _stale_note(self, out) -> None:
        """Build installs the workbench's lock as it is. If profiles.toml has moved on since
        (a newer geodatalab, a new pin), say so: Lock or Update brings it in, on request."""
        if self.keep_lock:
            return
        want = self.wanted_manifest()
        path = self.own_project(self.inst) / "pixi.toml"
        if want and not same_env(want, path.read_text(encoding="utf-8")):
            out("Note: profiles.toml has changed since this env was locked. It stays as it is; "
                "Lock (l) or Update (u) brings the changes in.")

    def _build_own(self, out):
        self._check_platform(self.inst)
        self._guard_apps()
        manifest, env = self.project()
        out(f"Installing the own env of '{self.inst.name}' from its pixi.lock ...")
        self._install(out, self.px("install", "--locked", manifest=manifest), manifest.parent / "pixi.lock",
                      "default", self.prefix(), f"Installing the env of '{self.inst.name}'")
        self._post_install(out, self.inst)
        out(f"Environment ready: {self.prefix()}")

    def _install(self, out, argv: list[str], lock: Path, env: str, prefix: Path, what: str) -> None:
        """pixi install with progress: installed packages (conda-meta/*.json) of the lock's count."""
        total = lock_package_count(lock, env, host_platform())
        stop = threading.Event()

        def watch() -> None:
            while not stop.wait(0.5):
                n = len(list((prefix / "conda-meta").glob("*.json")))
                progress(min(n, total), total, what)
        progress(0, total, what)
        t = threading.Thread(target=watch, daemon=True)
        t.start()
        try:
            run(argv, out, env=self.clean_env())
        finally:
            stop.set()
            t.join()
        progress(total, total, what)

    def _in_env(self, inst: Workbench, *cmd: str) -> list[str]:
        manifest, env = self.project(inst)
        return self.px("run", "--as-is", "-e", env, *cmd, manifest=manifest)  # never installs behind our back

    def _gtk_caches(self, out, inst) -> None:
        try:
            run(self._in_env(inst, "python", "-c", GTK_CACHES), out, env=self.clean_env())
        except GdlError:
            out("Could not make the GTK caches: a GUI app may miss icons or crash in file dialogs.")

    def _post_install(self, out, inst):
        bridge = ("import pathlib, shutil, subprocess, sys, sysconfig\n"
                  "g = shutil.which('grass')\n"
                  "p = g and subprocess.run([g, '--config', 'python_path'], capture_output=True, text=True).stdout.strip()\n"
                  "if p:\n"
                  "    (pathlib.Path(sysconfig.get_paths()['purelib']) / 'gis-bridge.pth').write_text(p + '\\n')\n"
                  "    sys.path.append(p); import grass.script; print('GRASS Python API bridged:', p)\n")
        env = self.clean_env()
        run(self._in_env(inst, "python", "-c", bridge), out, env=env)
        self._gtk_caches(out, inst)
        if cran := workbench_field(inst, "cran"):
            out(f"R packages not on conda-forge ({', '.join(cran)}) ...")
            run(self._in_env(inst, "Rscript", "-e", R_INSTALL, *cran), out, env=env)
        if exts := workbench_field(inst, "duckdb"):
            out("DuckDB extensions (so they load offline) ...")
            run(self._in_env(inst, "python", "-c", DUCKDB_INSTALL, *exts), out, env=env)
        if workbench_has(inst, "julia"):
            out("Installing IJulia ...")
            try:
                run(self._in_env(inst, "julia", "-e", IJULIA_INSTALL), out, env=env)
            except GdlError:
                out("IJulia install failed — Julia kernel unavailable.")
        try:
            run(self._in_env(inst, "python", "-m", "pip", "check"), out, env=env)
        except GdlError:
            out("pip check reported problems (see above).")

    def start(self, out):
        ensure_workspace(self.inst, out)
        if self.is_running():
            out("Already running.")
            return
        self._refuse_while_building()
        if self.inst.frontend == "none" and workbench_apps(self.inst):  # a GUI app workbench: Start opens it
            return self.launch(out)
        if not self.installed():
            raise GdlError(f"No pixi environment for profile '{self.inst.profile}'. Build it first.")
        self.check_frontend()
        if self.inst.frontend == "none":
            out("Front end is 'none' — nothing to start. Use the shell (h).")
            return
        if port_open(self.inst.port):
            raise GdlError(f"Port {self.inst.port} is already in use. Pick another port in Settings.")
        root, warnings = build_root(self.inst)
        for w in warnings:
            out(w)
        if "JUPYTER_TOKEN" in os.environ:
            token = os.environ["JUPYTER_TOKEN"]
        else:
            tf = self._f("token")
            if not tf.exists() or not tf.read_text().strip():
                tf.write_text(secrets.token_hex(24))
                if not WIN:
                    tf.chmod(0o600)
            token = tf.read_text().strip()
        bind, opened = os.environ.get("GDL_BIND", "127.0.0.1"), bool(self.inst.open and (root / self.inst.open).is_dir())
        if self.inst.frontend == "marimo":  # its file browser starts in the working folder
            args = ["marimo", "edit", "--headless", f"--host={bind}", f"--port={self.inst.port}",
                    "--token", f"--token-password={token}", "--skip-update-check"]
            cwd = root / self.inst.open if opened else root
        else:
            args = ["jupyter", "lab", "--no-browser", f"--ip={bind}", f"--port={self.inst.port}",
                    f"--ServerApp.root_dir={root}", f"--IdentityProvider.token={token}"]
            if opened:
                args.append(f"--ContentsManager.preferred_dir={self.inst.open}")
            cwd = root / "workspace"
        out(f"Starting [workbench {self.inst.name}, env {self.inst.env_name}, {self.inst.frontend}, "
            f"port {self.inst.port}] ...")
        env = self.clean_env(gdl_env(self.inst, str(root), service_urls(self.settings, internal=False)))
        pid = spawn_detached(self._in_env(self.inst, *args), env, cwd, self._f("jupyter.log"))
        self._f("jupyter.pid").write_text(str(pid))
        for _ in range(120):
            if not alive(pid):
                tail = self._f("jupyter.log").read_text(errors="replace").splitlines()[-20:]
                raise GdlError(f"{FRONTENDS.get(self.inst.frontend, 'The front end')} exited:\n" + "\n".join(tail))
            if port_open(self.inst.port):
                out("Ready.")
                return
            time.sleep(0.5)
        out("Still starting — check the logs.")

    def stop(self, out):
        pid = self._pid()
        if pid and alive(pid):
            out(f"Stopping Jupyter (pid {pid}) ...")
            kill_tree(pid)
        self._f("jupyter.pid").unlink(missing_ok=True)
        out("Stopped.")

    def logs(self, out, stop):
        follow_file(self._f("jupyter.log"), out, stop)

    def shell(self):
        if not self.installed():
            raise GdlError("Environment not installed. Build it first.")
        ensure_workspace(self.inst, lambda _: None)
        root, _ = build_root(self.inst)
        manifest, env = self.project()
        return (self.px("shell", "--as-is", "-e", env, manifest=manifest),
                self.clean_env(gdl_env(self.inst, str(root), service_urls(self.settings, internal=False))),
                root / "workspace")

    def exec_cmd(self, argv):
        self._refuse_while_building()
        if not self.installed():
            raise GdlError(f"'{self.inst.name}' has no environment yet. Build it first: gdl -w {self.inst.name} build")
        ensure_workspace(self.inst, lambda _: None)
        root, _ = build_root(self.inst)
        return (self._in_env(self.inst, *argv),
                self.clean_env(gdl_env(self.inst, str(root), service_urls(self.settings, internal=False))),
                root / "workspace")

    def token(self):
        tf = self._f("token")
        return tf.read_text().strip() if self.is_running() and tf.exists() else ""

    # ── GUI apps (pixi env only, next to any front end) ─────────────────────────

    def _app_file(self, app: dict, ext: str) -> Path:
        return self._f(f"app-{re.sub(r'[^a-z0-9]+', '-', app['label'].lower()).strip('-')}.{ext}")

    def _app_pid(self, app: dict) -> int | None:
        try:
            pid = int(self._app_file(app, "pid").read_text())
        except (OSError, ValueError):
            return None
        return pid if alive(pid) else None

    def apps_running(self) -> list[str]:
        return [a["label"] for a in workbench_apps(self.inst) if self._app_pid(a)]

    def _guard_apps(self) -> None:
        if open_ := self.apps_running():
            raise GdlError(f"{', '.join(open_)} of '{self.inst.name}' is open. Close it first.")

    def app_env(self, root: Path) -> dict:
        env = self.clean_env(gdl_env(self.inst, str(root), service_urls(self.settings, internal=False)))
        if self.inst.app_profile == "own":  # settings + plugins of this workbench only
            base = self.inst.state_dir / "app-profile"
            for var, sub in (("QGIS_CUSTOM_CONFIG_PATH", "qgis"), ("GRASS_CONFIG_DIR", "grass")):
                (base / sub).mkdir(parents=True, exist_ok=True)
                env[var] = str(base / sub)
        return env

    def linked_grass(self, out) -> str | None:
        """QGIS Processing runs GRASS as the `grass` command it finds on PATH (Linux, macOS). For
        `grass_from`, write a one-line `grass` into .gdl/<inst>/linked-bin that runs GRASS in that
        workbench's env (its own libraries: no clash with QGIS's), and return the folder."""
        name = self.inst.grass_from
        if not name or not wants_linked_grass(self.inst):
            return None
        why = None
        if name not in self.settings.names():
            why = f"workbench '{name}' is gone"
        else:
            other = self.settings.get(name)
            if other.backend != "pixi" or not workbench_has(other, "grass"):
                why = f"'{name}' has no GRASS on pixi any more"
            elif not Pixi(self.settings, other).installed():
                why = f"'{name}' isn't built yet (Build it, then open QGIS again)"
        if why:
            out(f"QGIS opens without GRASS tools: {why}. Settings → GRASS tools in QGIS.")
            return None
        manifest, env = Pixi(self.settings, other).project()
        folder = self.inst.state_dir / "linked-bin"
        folder.mkdir(parents=True, exist_ok=True)
        cmd = shlex.join([self.exe(), "run", "--as-is", "--manifest-path", str(manifest), "-e", env, "grass"])
        launcher = folder / "grass"
        launcher.write_text(f"#!/bin/sh\n# GRASS for QGIS Processing, from workbench '{name}' (written by gdl)\n"
                            f'exec {cmd} "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
        out(f"GRASS tools in QGIS (Processing toolbox): from the workbench '{name}'.")
        return str(folder)

    def launch(self, out, label: str | None = None, watch: Callable[[str], None] | None = None) -> None:
        """Open a GUI app of the workbench (the first one unless `label` names one). With `watch`
        (the TUI) return after a quick check and report a crash in the first ~20 s to watch(msg);
        without (the CLI, which exits) wait 3 s for one."""
        apps = workbench_apps(self.inst)
        app = next((a for a in apps if label in (None, a["label"])), None)
        if not app:
            raise GdlError(f"'{self.inst.name}' has no GUI app{f' {label}' if label else ''}. "
                           "Add one in Settings → Packages (qgis, qgis-ltr, grass), pixi only.")
        self._refuse_while_building()
        if not self.installed():  # a GUI app: opening it is all you ask for, so build first
            out(f"{app['label']} isn't installed yet: building its environment first.")
            self.build(out)
        elif gtk_caches_missing(self.prefix()):  # an env built before gdl made them
            self._gtk_caches(out, self.inst)
        if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            raise GdlError(f"No display here (DISPLAY / WAYLAND_DISPLAY unset): {app['label']} is a GUI app, "
                           "so run gdl from a terminal in your graphical session.")
        if pid := self._app_pid(app):
            out(f"{app['label']} is already open (pid {pid}).")
            return
        ensure_workspace(self.inst, out)
        root, warnings = build_root(self.inst)
        for w in warnings:
            out(w)
        log = self._app_file(app, "log")
        out(f"Opening {app['label']} [workbench {self.inst.name}] ...")
        env = self.app_env(root)
        if app.get("package") == "qgis" and (linked := self.linked_grass(out)):
            env["PATH"] = linked + os.pathsep + env.get("PATH", "")
        if sys.platform.startswith("linux"):
            env.update({k: v for k, v in app.get("linux_env", {}).items() if k not in os.environ})  # e.g. LTR: X11
            env.update(host_gpu_env(env))
        pid = spawn_detached(self._in_env(self.inst, *shlex.split(app["command"])), env, root / "workspace", log)
        self._app_file(app, "pid").write_text(str(pid))

        def died() -> str:
            return f"{app['label']} exited:\n" + "\n".join(log.read_text(errors="replace").splitlines()[-15:])
        for _ in range(2 if watch else 6):  # an app that can't start usually dies within seconds
            time.sleep(0.5)
            if not alive(pid):
                raise GdlError(died())
        if watch:
            def follow() -> None:
                for _ in range(40):
                    time.sleep(0.5)
                    if not alive(pid):
                        watch(died())
                        return
            threading.Thread(target=follow, daemon=True).start()
        out(f"{app['label']} is starting (log: {log}).")
        if self.in_menu() and "Icon=applications-science" in self.menu_entry().read_text(encoding="utf-8"):
            self.add_to_menu(lambda _: None, app["label"])  # added before it was installed: now with its icon

    # ── the desktop's app menu (Linux: an XDG .desktop entry) ──────────────────

    def menu_entry(self) -> Path:
        """~/.local/share/applications/geodatalab-<workbench>-<checkout>.desktop"""
        import hashlib
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
        return base / f"geodatalab-{self.inst.name}-{hashlib.sha1(str(ROOT).encode()).hexdigest()[:6]}.desktop"

    def in_menu(self) -> bool:
        return self.menu_entry().exists()

    def _app_icon(self, app: dict) -> str:
        """The app's own icon from its env (scalable first, then the biggest PNG), else a generic name."""
        icons = self.prefix() / "share" / "icons"
        found = sorted(icons.glob(f"**/*{app['package']}*.svg")) if icons.is_dir() else []
        if not found and icons.is_dir():
            pngs = list(icons.glob(f"**/*{app['package']}*.png"))
            size = lambda p: int(m.group(1)) if (m := re.search(r"(\d+)x\d+", str(p))) else 0  # noqa: E731
            found = sorted(pngs, key=size, reverse=True)
        return str(found[0]) if found else "applications-science"

    def add_to_menu(self, out, label: str | None = None) -> Path:
        """Put the app into the desktop's app menu: clicking it runs `gdl -w <workbench> app`
        (installs the env the first time, then opens the app)."""
        if not sys.platform.startswith("linux"):
            raise GdlError("Adding to the app menu works on Linux for now.")
        apps = workbench_apps(self.inst)
        app = next((a for a in apps if label in (None, a["label"])), None)
        if not app:
            raise GdlError(f"'{self.inst.name}' has no GUI app to put in the menu.")

        def q(arg: str) -> str:  # Desktop Entry quoting
            return arg if re.fullmatch(r"[\w@%+=:,./-]+", arg) else '"' + re.sub(r'(["`$\\])', r"\\\1", arg) + '"'
        cmd = [self.exe(), "run", "--manifest-path", str(self.MANIFEST), "gdl", "-w", self.inst.name, "app", app["label"]]
        if os.environ.get("GDL_CONFIG"):
            cmd = ["env", f"GDL_CONFIG={os.environ['GDL_CONFIG']}", *cmd]
        entry = self.menu_entry()
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text("\n".join([
            "[Desktop Entry]", "Type=Application",
            f"Name={app['label']} ({self.inst.name})",
            f"Comment=geodatalab workbench '{self.inst.name}' (pixi env)",
            "Exec=" + " ".join(q(a).replace("%", "%%") for a in cmd),
            f"Icon={self._app_icon(app)}", "Terminal=false", "StartupNotify=true",
            "Categories=Science;Geography;",
            f"X-Geodatalab-Checkout={ROOT}", f"X-Geodatalab-Workbench={self.inst.name}", ""]), encoding="utf-8")
        out(f"Added {app['label']} to the app menu ({entry}).")
        return entry

    def remove_from_menu(self, out) -> None:
        entry = self.menu_entry()
        if entry.exists():
            entry.unlink()
            out(f"Removed '{self.inst.name}' from the app menu.")

    def app_versions(self) -> dict[str, str]:
        """{label: installed version} of the workbench's GUI apps (from conda-meta)."""
        meta = self.prefix() / "conda-meta"
        out: dict[str, str] = {}
        for app in workbench_apps(self.inst):
            for f in sorted(meta.glob(f"{app['package']}-[0-9]*.json")):
                m = re.match(rf"{re.escape(app['package'])}-([0-9][^-]*)-", f.name)
                if m:
                    out[app["label"]] = m.group(1)
        return out

    def app_updates(self) -> dict[str, str]:
        """{label: newer version} pixi would move the apps to on Update (asks the channels)."""
        if not self.owns_env():
            return {}
        manifest, _ = self.project()
        try:
            data = json.loads(capture([self.exe(), "update", "--dry-run", "--json", "--manifest-path", str(manifest)],
                                      env=self.clean_env()) or "{}")
        except json.JSONDecodeError:
            return {}
        newer: dict[str, str] = {}
        apps = {a["package"]: a["label"] for a in workbench_apps(self.inst)}
        for plats in data.get("environment", {}).values():
            for changes in plats.values():
                for c in changes:
                    url = (c.get("after") or {}).get("conda", "")
                    if c.get("name") in apps and (m := re.search(rf"/{re.escape(c['name'])}-([0-9][^-]*)-", url)):
                        newer[apps[c["name"]]] = m.group(1)
        return newer

    def status(self):
        name = f"own ({self.inst.profile})" if self.owns_env() else self.inst.env_name
        lines = [f"Env:      {name}  "
                 + (str(self.prefix()) if self.installed() else "(not installed — build it)"),
                 f"Root:     {self.inst.state_dir / 'root'}",
                 f"Log:      {self._f('jupyter.log')}",
                 f"Lock:     {'pixi.lock' if self.LOCK.exists() else 'none (next build solves latest)'}"]
        pid = self._pid()
        if pid and self.is_running():
            lines.insert(0, f"Pid:      {pid}")
        return lines

    def clean(self, out, images=False):
        if self.is_running():
            self.stop(out)
        self._guard_apps()
        if self.owns_env():
            run(self.px("clean", manifest=self.project()[0]), out, env=self.clean_env())
            out(f"Removed the own env of '{self.inst.name}' (its recipe stays; Build reinstalls it).")
            return
        self._guard_env(self.inst.profile)
        run(self.px("clean", "-e", self.inst.env_name), out, env=self.clean_env())
        out(f"Removed pixi environment '{self.inst.env_name}'.")


def backend_for(settings: Settings, inst: Workbench) -> Backend:
    return {"container": Container, "pixi": Pixi}[inst.backend](settings, inst)
