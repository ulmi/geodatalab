"""Update geodatalab itself: the checkout is a git clone, updated by fast-forward only.

check()  fetches (never prompts) and says how far behind the checkout is and why it
         can't update (local changes, own commits, another branch, no git).
apply()  `git merge --ff-only`, reinstalls the manager's env when its packages changed,
         and records which container workbenches need a Build; pixi workbenches are told
         live (hint) because their own lock stays as it is until Lock.
The running manager keeps its old code: the TUI offers a restart, the CLI says so.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .backends import Out, Pixi, backend_for, gen, run, same_env
from .config import ROOT, GdlError, Settings
from .recipe import extract_lock

RELEASES = "https://github.com/ulmi/geodatalab/releases"
NEEDS = "needs-build.json"      # in .gdl/: {workbench: why} container images older than their recipe
CHECKED = "update-check.json"   # in .gdl/: when it last checked or asked
ASK_DAYS = 15                   # like oh-my-bash: ask at start every ~2 weeks, never fetch unasked

# files baked into a container image: a change in old..new means "Build" for that profile
IMAGE_FILES = ("Dockerfile", "entrypoint.sh", "requirements/build.txt", "requirements/install_cran.R",
               "requirements/image-constraints.txt", "tests/smoke.py")
PROFILE_FILES = ("requirements/locks/{p}.lock", "requirements/{p}.txt", "requirements/{p}.system",
                 "requirements/{p}.cran", "requirements/{p}.duckdb")


def state(name: str) -> Path:
    return config.STATE_ROOT / name  # looked up at call time (tests patch it)


def git(*args: str, timeout: int = 60) -> str:
    """git in the checkout; never asks for a password or passphrase (no one could answer)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0",
           "GIT_SSH_COMMAND": os.environ.get("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")}
    try:
        p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, env=env,
                           timeout=timeout, errors="replace", check=False)
    except subprocess.TimeoutExpired:
        raise GdlError(f"git {args[0]} took too long (no network?).") from None
    if p.returncode:
        lines = [x.strip() for x in (p.stderr or p.stdout).splitlines() if x.strip()]
        # the line that says what went wrong, not git's trailing advice ("and the repository exists.")
        why = next((x for x in lines if x.startswith(("fatal:", "error:"))), lines[0] if lines else "failed")
        raise GdlError(f"git {args[0]}: {why}")
    return p.stdout.rstrip()  # not strip(): porcelain lines start with a space


def version(changelog: str) -> str:
    """The newest release named in a CHANGELOG: 'v0.5 "Altered States"'."""
    m = re.search(r"^## (v[\w.]+(?: \"[^\"]*\")?)", changelog, re.MULTILINE)
    return m.group(1) if m else ""


def news(old: str, new: str) -> str:
    """The CHANGELOG sections `new` has above the newest one `old` already had."""
    top = version(old)
    parts, out = re.split(r"^(?=## )", new, flags=re.MULTILINE), []
    for part in parts[1:]:
        if top and part.startswith(f"## {top}"):
            break
        out.append(part.rstrip())
    return "\n\n".join(out)


@dataclass
class Check:
    behind: int = 0
    reason: str = ""           # why it can't update ("" = it can, or is up to date)
    here: str = ""             # version of this checkout
    there: str = ""            # version upstream
    commit: str = ""           # this checkout's commit (short)
    log: list[str] = field(default_factory=list)
    news: str = ""

    @property
    def can_update(self) -> bool:
        return self.behind > 0 and not self.reason

    def summary(self) -> str:
        if self.reason:
            return self.reason
        if not self.behind:
            return f"Up to date ({self.here or self.commit})."
        to = f" → {self.there}" if self.there and self.there != self.here else ""
        return f"geodatalab {self.here}{to}: {self.behind} new change{'s' * (self.behind != 1)}."


def show(rev: str, path: str) -> str:
    try:
        return git("show", f"{rev}:{path}")
    except GdlError:
        return ""


def public_url(url: str) -> str:
    """git@github.com:ulmi/geodatalab.git → https://github.com/ulmi/geodatalab.git ('' if not ssh)."""
    m = re.match(r"(?:ssh://)?[\w.-]+@([\w.-]+)[:/](.+)$", url)
    return f"https://{m.group(1)}/{m.group(2)}" if m else ""


def fetch_upstream(upstream: str) -> None:
    """Fetch the remote as configured; if that's ssh and the key can't be used without asking
    (no agent, a passphrase), fetch the same public repo over https instead — no key needed
    to read it — into the same remote-tracking branch."""
    remote, branch = upstream.split("/", 1)
    try:
        git("fetch", "--quiet", remote)
    except GdlError as e:
        url = public_url(git("remote", "get-url", remote))
        if not url:
            raise
        try:
            git("fetch", "--quiet", url, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}")
        except GdlError:
            raise e from None


def check(fetch: bool = True) -> Check:
    if not shutil.which("git"):
        return Check(reason=f"git isn't installed, so gdl can't update itself. New releases: {RELEASES}")
    if not (ROOT / ".git").exists():
        return Check(reason=f"This geodatalab isn't a git clone (a download?). New releases: {RELEASES}")
    c = Check(commit=git("rev-parse", "--short", "HEAD"))
    c.here = version(show("HEAD", "CHANGELOG.md"))
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        c.reason = "Not on a branch (detached HEAD): check out main to update."
        return c
    try:
        upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except GdlError:
        c.reason = f"Branch '{branch}' follows no remote branch: nothing to update from."
        return c
    if fetch:
        fetch_upstream(upstream)
    ahead, behind = map(int, git("rev-list", "--left-right", "--count", "HEAD...@{u}").split())
    c.behind = behind
    if behind:
        c.log = git("log", "--oneline", "--no-decorate", "HEAD..@{u}").splitlines()
        new = show("@{u}", "CHANGELOG.md")
        c.there, c.news = version(new), news(show("HEAD", "CHANGELOG.md"), new)
    if behind and ahead:
        c.reason = (f"This checkout has {ahead} commit(s) that {upstream} doesn't, and {upstream} has {behind} new: "
                    "they have diverged. Update with git yourself (git pull --rebase).")
    elif behind and (dirty := git("status", "--porcelain", "--untracked-files=no").splitlines()):
        files = ", ".join(line[3:] for line in dirty[:8]) + (f" and {len(dirty) - 8} more" if len(dirty) > 8 else "")
        c.reason = (f"{behind} new change(s), but files here were changed: {files}. Commit or undo them "
                    "(git stash), then update.")
    return c


def remember_check(c: Check) -> None:
    state(CHECKED).parent.mkdir(exist_ok=True)
    now = time.time()  # a check also restarts the ask clock: no question right after one
    state(CHECKED).write_text(json.dumps({"when": now, "checked": now, "behind": c.behind, "summary": c.summary()}))


def last() -> dict:
    try:
        return json.loads(state(CHECKED).read_text())
    except (OSError, ValueError):
        return {}


def due() -> bool:
    """Time to ask "check for an update?" at start (every ASK_DAYS). The clock restarts
    here, before asking, so "no" means no question for another ASK_DAYS. The very
    first start only starts the clock."""
    seen = last()
    if "when" in seen and time.time() - seen["when"] <= ASK_DAYS * 86400:
        return False
    state(CHECKED).parent.mkdir(exist_ok=True)
    state(CHECKED).write_text(json.dumps({**seen, "when": time.time()}))
    return "when" in seen


@dataclass
class Applied:
    old: str
    new: str
    restart: bool              # the manager's code or env changed: the running gdl is out of date
    rebuild: dict[str, str]    # workbench → what to do


def apply(settings: Settings, out: Out) -> Applied:
    c = check(fetch=False)
    if not c.can_update:
        raise GdlError(c.summary())
    old, old_lock = git("rev-parse", "HEAD"), show("HEAD", "pixi.lock")
    out(f"Updating {c.here or c.commit} → {c.there or 'latest'} ({c.behind} change(s)) ...")
    git("merge", "--ff-only", "@{u}")
    new = git("rev-parse", "HEAD")
    changed = git("diff", "--name-only", old, new).splitlines()
    out(f"Updated to {new[:12]}. Going back is one command: git -C {ROOT} reset --hard {old[:12]}")
    if gen().main(["--check"]):
        out("Note: the generated pixi.toml / requirements don't match profiles.toml (they should arrive "
            "committed); the next Build or Lock regenerates them.")
    restart = any(p.startswith("gdl/") for p in changed)
    try:
        manager_changed = extract_lock(old_lock, "default") != extract_lock(show("HEAD", "pixi.lock"), "default")
    except (GdlError, ValueError):
        manager_changed = "pixi.lock" in changed
    if manager_changed:
        out("The manager's own packages changed: installing them ...")
        run([Pixi.exe(), "install", "-e", "default", "--manifest-path", str(ROOT / "pixi.toml")], out,
            env=Pixi.clean_env())
        restart = True
    needs = mark_containers(settings, changed)
    rebuild = {**{n: hint(settings, n) for n in settings.names()}, **needs}
    rebuild = {n: why for n, why in rebuild.items() if why}
    for n, why in rebuild.items():
        out(f"  {n}: {why}")
    if not rebuild:
        out("No workbench needs anything: they keep working as they are.")
    return Applied(old, new, restart, rebuild)


def mark_containers(settings: Settings, changed: list[str]) -> dict[str, str]:
    """Container workbenches whose image recipe is among the changed files: 'needs Build'
    until their next Build (kept in .gdl/needs-build.json)."""
    try:
        needs = json.loads(state(NEEDS).read_text())
    except (OSError, ValueError):
        needs = {}
    for n in settings.names():
        inst = settings.get(n)
        if inst.is_service or inst.backend != "container":
            continue
        files = set(IMAGE_FILES) | {f.format(p=inst.profile) for f in PROFILE_FILES}
        hit = sorted(files & set(changed))
        if hit and backend_for(settings, inst).installed():
            needs[n] = f"Build (b): the image recipe changed ({', '.join(hit[:3])}{' …' if len(hit) > 3 else ''})"
    if needs:
        state(NEEDS).parent.mkdir(exist_ok=True)
        state(NEEDS).write_text(json.dumps(needs, indent=1))
    return needs


def built(name: str) -> None:
    """A Build of `name` finished: its image is current again."""
    try:
        needs = json.loads(state(NEEDS).read_text())
    except (OSError, ValueError):
        return
    if needs.pop(name, None) is not None:
        state(NEEDS).write_text(json.dumps(needs, indent=1))


def hint(settings: Settings, name: str) -> str:
    """What a workbench needs to follow this geodatalab ('' = nothing). pixi: worked out
    live; containers: recorded by apply()."""
    inst = settings.get(name)
    if inst.is_service:
        return ""
    if inst.backend == "container":
        try:
            return json.loads(state(NEEDS).read_text()).get(name, "")
        except (OSError, ValueError):
            return ""
    be = backend_for(settings, inst)
    try:
        if not be.installed():
            return ""
        if not be.owns_env():
            return "Build (b): it moves to its own lock (same versions)"
        want = be.wanted_manifest()
        have = (be.own_project(inst) / "pixi.toml").read_text(encoding="utf-8")
    except (GdlError, OSError):
        return ""
    if want and not same_env(want, have):
        return "Lock (l): its profile changed in this geodatalab (the env stays as it is until then)"
    return ""
