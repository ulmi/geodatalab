#!/usr/bin/env python3
"""Package audit: a report on every package in requirements/profiles.toml.

Report only, changes nothing. For each package: where it is (bundles, profiles,
source), the locked versions (pixi.lock, the image's uv locks), the newest
release and its date (conda-forge via `pixi search`, PyPI, CRAN / r-universe),
the platforms it exists on, and flags:

  stale      newest release older than STALE_DAYS: maybe unmaintained
  behind     the lock is a major version, or more than BEHIND_DAYS, behind the newest
  pin        a version pin: is it still needed? (judgment; the table shows the facts)
  gap        missing on a platform a profile containing it is locked for
  lift       ONLY_ON / TARGET_ONLY excludes a platform where it now exists
  conda-now  PyPI_ONLY, but conda-forge has it now
  yanked     the locked PyPI version is yanked
  inactive   PyPI classifier "Development Status :: 7 - Inactive"
  archived   removed from CRAN
  split      pixi.lock holds different versions of it in different profiles / platforms
  overlap    in more than one bundle

Needs only the standard library, pixi on PATH and the network. Run it with any
Python >= 3.11, e.g.  python3 tools/audit_packages.py --out audit.md
(on a noexec checkout: python3 /path/to/checkout/tools/audit_packages.py ...).
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "envs" / "pixi"))
import gen_pixi as gp  # noqa: E402

STALE_DAYS = 730
BEHIND_DAYS = 365
UA = {"User-Agent": "geodatalab-audit"}
TODAY = dt.date.today()
PRE = {"a", "b", "c", "rc", "dev", "alpha", "beta", "pre", "preview"}
CRAN_UNIVERSE = {"lasR": "https://r-lidar.r-universe.dev/api/packages/lasR"}  # not on CRAN


# ── versions ───────────────────────────────────────────────────────────────────

def vtokens(v: str) -> list[str]:
    return re.findall(r"\d+|[a-z]+", v.lower())


def vkey(v: str) -> tuple:
    return tuple((1, int(t)) if t.isdigit() else (0, t) for t in vtokens(v))


def is_pre(v: str) -> bool:
    return any(t in PRE for t in vtokens(v))


def major(v: str) -> int | None:
    m = re.match(r"\d+", v or "")
    return int(m.group()) if m else None


def newest(versions) -> str | None:
    vs = [v for v in versions if v]
    final = [v for v in vs if not is_pre(v)] or vs
    return max(final, key=vkey) if final else None


def days(d: dt.date | None) -> int | None:
    return (TODAY - d).days if d else None


# ── what profiles.toml asks for ────────────────────────────────────────────────

class Pkg:
    def __init__(self, source: str, name: str):
        self.source = source      # conda-forge | PyPI-only | CRAN | apt | system
        self.name = name          # the name looked up (conda name, PyPI name, CRAN name)
        self.pip = ""             # PyPI name when it also is a pip package (image)
        self.bundles: list[str] = []
        self.pins: list[str] = []
        self.channel = ""
        self.locked: dict[str, set[str]] = {}   # platform -> versions in pixi.lock
        self.by_env: dict[tuple, str] = {}       # (profile, platform) -> version in pixi.lock
        self.plat_new: dict[str, str] = {}       # platform -> newest version there
        self.image: set[str] = set()             # versions in the image's uv locks
        self.claimed: set[str] = set()           # platforms its profiles are locked for
        self.avail: dict[str, bool] = {}         # platform -> exists on conda-forge
        self.new = None                           # newest version
        self.new_date: dt.date | None = None
        self.dates: dict[str, dt.date] = {}       # version -> first release date
        self.info: dict = {}                      # source-specific extras
        self.flags: list[tuple[str, str]] = []



def inventory(bundles: dict, profiles: dict) -> tuple[dict, dict[str, list[str]], list[str], list[str]]:
    """{(source, name): Pkg}, bundle -> profiles, apt packages, duckdb extensions."""
    pkgs: dict[tuple, Pkg] = {}
    apt: list[str] = []
    ext: list[str] = []

    def add(source, name, bundle, pin="", pip="", channel=""):
        p = pkgs.setdefault((source, name, channel), Pkg(source, name))
        if bundle not in p.bundles:
            p.bundles.append(bundle)
        if pin and pin not in p.pins:
            p.pins.append(pin)
        p.pip = p.pip or pip
        p.channel = channel
        return p

    for b, spec in bundles.items():
        for entry in spec.get("conda", []):
            name, rest = gp.split_name(entry)
            add("conda-forge", name, b, rest, channel=spec.get("channel", ""))
        for entry in spec.get("pip", []):
            raw, rest = gp.split_name(entry)
            n = gp.norm(raw)
            if n in gp.PYPI_ONLY:
                add("PyPI-only", n, b, rest, pip=n)
            else:
                add("conda-forge", gp.RENAME.get(n, n), b, rest, pip=n)
        for name in spec.get("cran", []):
            add("CRAN", name, b)
        for part in spec.get("system", []):
            if part.startswith("apt:"):
                apt.append(part[4:]) if part[4:] not in apt else None
            else:
                add("system", part, b)
        ext += [e for e in spec.get("duckdb", []) if e not in ext]
    for n in gp.MANAGER:
        add("conda-forge", n, "(manager)")
    for n in gp.MANAGER_LINUX:
        add("conda-forge", n, "(manager)").info["only"] = ["linux-64"]
    used_by = {b: [p for p, prof in profiles.items() if b in prof.get("bundles", [])] for b in bundles}
    used_by["(manager)"] = ["default"]
    return pkgs, used_by, apt, ext


# ── locks ──────────────────────────────────────────────────────────────────────

def pixi_lock() -> dict[str, dict[str, dict[str, str]]]:
    """env -> platform -> {package name: version} from pixi.lock (conda + pypi)."""
    out: dict = {}
    env = plat = None
    section = None
    for line in (ROOT / "pixi.lock").read_text(encoding="utf-8").splitlines():
        if not line.startswith(" "):
            section = line.rstrip(":")
            continue
        if section != "environments":
            continue
        if re.fullmatch(r"  \S.*:", line):
            env = line.strip()[:-1]
            out[env] = {}
        elif re.fullmatch(r"      [a-z0-9-]+:", line):
            plat = line.strip()[:-1]
            out[env][plat] = {}
        elif line.startswith("      - conda: "):
            fn = line.rsplit("/", 1)[1]
            fn = re.sub(r"\.(conda|tar\.bz2)$", "", fn)
            name, ver, _build = fn.rsplit("-", 2)
            out[env][plat][name] = ver
        elif line.startswith("      - pypi: "):
            fn = line.rsplit("/", 1)[1]
            m = re.match(r"([^-]+)-([^-]+?)(?:-|\.tar\.gz|\.zip)", fn)
            if m:
                out[env][plat][gp.norm(m.group(1))] = m.group(2)
    return out


def uv_locks() -> dict[str, dict[str, str]]:
    """image profile -> {pip name: version} from requirements/locks/*.lock."""
    out = {}
    for f in sorted((ROOT / "requirements" / "locks").glob("*.lock")):
        out[f.stem] = {gp.norm(m.group(1)): m.group(2)
                       for m in re.finditer(r"^([A-Za-z0-9_.\-]+)==(\S+)", f.read_text(), re.M)}
    return out


def git_date(path: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%cs", "--", path],
                           capture_output=True, text=True, timeout=30)
        if r.stdout.strip():
            return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return dt.date.fromtimestamp((ROOT / path).stat().st_mtime).isoformat() + " (mtime)"


# ── lookups (cached) ───────────────────────────────────────────────────────────

class Cache:
    def __init__(self, path: Path | None):
        self.path = path
        self.data = json.loads(path.read_text()) if path and path.exists() else {}

    def get(self, key, fn):
        if key not in self.data:
            self.data[key] = fn()
        return self.data[key]

    def save(self):
        if self.path:
            self.path.write_text(json.dumps(self.data))


def fetch_json(url: str):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"_error": e.code}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        return {"_error": str(e)}


def fetch_text(url: str):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return f"_error {e.code}"
    except (urllib.error.URLError, TimeoutError) as e:
        return f"_error {e}"


def conda_search(name: str, plat: str, channel: str = "") -> list[list]:
    """[[version, timestamp ms], …] of `name` for plat + noarch ([] = none)."""
    cmd = ["pixi", "search", "--json", "-p", plat, name]
    if channel:
        cmd[2:2] = ["-c", channel]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return [["?timeout", 0]]
    if r.returncode or "{" not in r.stdout:
        return []
    data = json.loads(r.stdout[r.stdout.index("{"):])
    return [[rec["version"], rec.get("timestamp") or 0]
            for recs in data.values() for rec in recs if rec.get("name") == name]


def pypi(name: str) -> dict:
    d = fetch_json(f"https://pypi.org/pypi/{name}/json")
    if "_error" in d:
        return d
    rel = {}
    for v, files in d.get("releases", {}).items():
        times = [f["upload_time"][:10] for f in files if f.get("upload_time")]
        if times:
            rel[v] = {"date": min(times), "yanked": all(f.get("yanked") for f in files)}
    return {"version": d["info"]["version"], "releases": rel,
            "classifiers": [c for c in d["info"].get("classifiers", []) if c.startswith("Development Status")]}


def cran(name: str) -> dict:
    if name in CRAN_UNIVERSE:
        d = fetch_json(CRAN_UNIVERSE[name])
        return {"version": d.get("Version"), "date": (d.get("_published") or "")[:10],
                "where": "r-universe", "archived": False} if "_error" not in d else d
    d = fetch_json(f"https://crandb.r-pkg.org/{name}")
    page = fetch_text(f"https://cran.r-project.org/web/packages/{name}/index.html")
    archived = "removed from the CRAN repository" in page or page.startswith("_error 404")
    if "_error" in d:
        return {"archived": archived, "_error": d["_error"]}
    return {"version": d.get("Version"), "date": (d.get("Date/Publication") or "")[:10],
            "where": "CRAN", "archived": archived}


# ── audit ──────────────────────────────────────────────────────────────────────

def to_date(s) -> dt.date | None:
    if not s:
        return None
    if isinstance(s, (int, float)):
        return dt.datetime.fromtimestamp(s / 1000, dt.timezone.utc).date() if s else None
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        return None


def audit(cache: Cache, workers: int) -> dict:
    bundles, profiles = gp.load()
    pkgs, used_by, apt, ext = inventory(bundles, profiles)
    lock = pixi_lock()
    uv = uv_locks()

    # locked versions + claimed platforms
    for p in pkgs.values():
        profs = {q for b in p.bundles for q in used_by[b]}
        for prof in profs:
            env = gp.env_name(prof)
            if prof in profiles and profiles[prof].get("own_env"):
                p.claimed |= set(gp.resolve(bundles, profiles[prof]["bundles"])[3])
                continue
            for plat, names in lock.get(env, {}).items():
                if plat not in p.info.get("only", [plat]) or p.source not in ("conda-forge", "PyPI-only"):
                    continue
                p.claimed.add(plat)
                v = names.get(p.name) or names.get(gp.norm(p.name))
                if v:
                    p.locked.setdefault(plat, set()).add(v)
                    p.by_env[(prof, plat)] = v
            if p.pip and prof in uv and p.pip in uv[prof]:
                p.image.add(uv[prof][p.pip])
        p.info["profiles"] = sorted(profs, key=lambda q: list(profiles).index(q) if q in profiles else -1)

    # lookups, in parallel
    jobs = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        for p in pkgs.values():
            if p.source == "conda-forge" or (p.source == "PyPI-only"):
                for plat in gp.PLATFORMS:
                    k = f"conda|{p.channel}|{p.name}|{plat}"
                    jobs[k] = ex.submit(cache.get, k, lambda n=p.name, pl=plat, c=p.channel: conda_search(n, pl, c))
            if p.pip:
                k = f"pypi|{p.pip}"
                jobs[k] = ex.submit(cache.get, k, lambda n=p.pip: pypi(n))
            if p.source == "CRAN":
                k = f"cran|{p.name}"
                jobs[k] = ex.submit(cache.get, k, lambda n=p.name: cran(n))
        res = {k: f.result() for k, f in jobs.items()}

    for p in pkgs.values():
        if p.source in ("conda-forge", "PyPI-only"):
            recs = []
            for plat in gp.PLATFORMS:
                r = res[f"conda|{p.channel}|{p.name}|{plat}"]
                p.avail[plat] = bool(r)
                if r:
                    p.plat_new[plat] = newest(v for v, _ in r)
                recs += r
            for v, ts in recs:
                d = to_date(ts)
                if d and (v not in p.dates or d < p.dates[v]):
                    p.dates[v] = d
            if p.source == "conda-forge":
                p.new = newest(p.dates) or newest(v for v, _ in recs)
                p.new_date = p.dates.get(p.new)
        py = res.get(f"pypi|{p.pip}") if p.pip else None
        if py and "_error" not in py:
            p.info["pypi"] = py["version"]
            p.info["pypi_date"] = py["releases"].get(py["version"], {}).get("date")
            p.info["classifiers"] = py["classifiers"]
            p.info["pypi_rel"] = py["releases"]
            if p.source == "PyPI-only":
                p.new, p.new_date = py["version"], to_date(p.info["pypi_date"])
        elif py:
            p.info["pypi_error"] = py["_error"]
        if p.source == "CRAN":
            c = res[f"cran|{p.name}"]
            p.new, p.new_date = c.get("version"), to_date(c.get("date"))
            p.info["cran"] = c
        flag(p, {q: set(lock.get(gp.env_name(q), {})) for q in profiles})
    return {"pkgs": pkgs, "bundles": bundles, "profiles": profiles, "used_by": used_by,
            "apt": apt, "ext": ext, "lock": lock, "uv": uv}


def flag(p: Pkg, plats_of: dict[str, set[str]]) -> None:
    f = p.flags
    # upstream release date: PyPI when it is a pip package (conda-forge dates are build dates)
    up_date = to_date(p.info.get("pypi_date")) or p.new_date
    if p.source != "system" and up_date and days(up_date) > STALE_DAYS:
        f.append(("stale", f"newest {p.info.get('pypi') or p.new} released {up_date} ({days(up_date) // 365}+ years)"))
    if p.source == "CRAN" and p.info.get("cran", {}).get("archived"):
        f.append(("archived", "removed from CRAN"))
    # behind: pixi lock vs conda-forge
    lv = newest({v for vs in p.locked.values() for v in vs})
    if p.source in ("conda-forge", "PyPI-only") and lv and p.new and vkey(lv) < vkey(p.new):
        ld, nd = p.dates.get(lv), p.dates.get(p.new)
        if p.source == "PyPI-only":
            rel = p.info.get("pypi_rel", {})
            ld, nd = to_date(rel.get(lv, {}).get("date")), to_date(rel.get(p.new, {}).get("date"))
        if major(lv) is not None and major(p.new) is not None and major(lv) < major(p.new):
            f.append(("behind", f"pixi lock {lv} → {p.new} (major)"))
        elif ld and nd and (nd - ld).days > BEHIND_DAYS:
            f.append(("behind", f"pixi lock {lv} ({ld}) → {p.new} ({nd})"))
    # behind: image lock vs PyPI
    iv = newest(p.image)
    rel = p.info.get("pypi_rel", {})
    if iv and p.info.get("pypi") and vkey(iv) < vkey(p.info["pypi"]):
        ld, nd = to_date(rel.get(iv, {}).get("date")), to_date(p.info.get("pypi_date"))
        if (major(iv) or 0) < (major(p.info["pypi"]) or 0):
            f.append(("behind", f"image lock {iv} → {p.info['pypi']} (major)"))
        elif ld and nd and (nd - ld).days > BEHIND_DAYS:
            f.append(("behind", f"image lock {iv} ({ld}) → {p.info['pypi']} ({nd})"))
    for v in p.image | {v for vs in p.locked.values() for v in vs}:
        if rel.get(v, {}).get("yanked"):
            f.append(("yanked", f"{v} is yanked on PyPI"))
    if any("Inactive" in c for c in p.info.get("classifiers", [])):
        f.append(("inactive", "PyPI says Development Status :: 7 - Inactive"))
    for pin in p.pins:
        locked = ", ".join(sorted({v for vs in p.locked.values() for v in vs}, key=vkey)) or "—"
        m = re.fullmatch(r"=([\d.]+)\.\*", pin)
        series = ""
        if m:
            inside = newest(v for v in p.dates if v.startswith(m.group(1) + "."))
            series = f", newest {m.group(1)}.x {inside or '?'} ({p.dates.get(inside, '?')})"
        f.append(("pin", f"{p.name}{pin}: locked {locked}, newest {p.new or '?'} ({p.new_date or '?'}){series}"))
    # different versions across profiles / platforms in the one pixi.lock
    lv_all = {v for vs in p.locked.values() for v in vs}
    if len(lv_all) > 1:
        top = max(lv_all, key=vkey)
        older = {}
        for (prof, plat), v in p.by_env.items():
            if v != top:
                older.setdefault(v, {}).setdefault(prof, []).append(plat)
        parts = []
        for v in sorted(older, key=vkey):
            who = "; ".join(f"{prof}" + ("" if set(pl) >= plats_of.get(prof, set()) else f" ({', '.join(sorted(pl))})")
                            for prof, pl in older[v].items())
            parts.append(f"{v}: {who}")
        f.append(("split", f"newest locked {top}; older: " + " · ".join(parts)))
    if p.avail:
        if p.source == "PyPI-only" and any(p.avail.values()):
            f.append(("conda-now", "on conda-forge: " + ", ".join(k for k, v in p.avail.items() if v)))
        if p.source == "conda-forge":
            missing = sorted(pl for pl in p.claimed if not p.avail.get(pl))
            handled = set(gp.TARGET_ONLY.get(p.name, gp.PLATFORMS))
            gaps = [pl for pl in missing if pl in handled]
            if gaps:
                f.append(("gap", "not on conda-forge for " + ", ".join(gaps) + " (a profile with it is locked there)"))
            limits = gp.ONLY_ON.get(p.name) or gp.TARGET_ONLY.get(p.name)
            if limits:
                now = [pl for pl in gp.PLATFORMS if pl not in limits and p.avail.get(pl)]
                if now:
                    there = ", ".join(f"{pl} {p.plat_new.get(pl)} ({p.dates.get(p.plat_new.get(pl), '?')})" for pl in now)
                    f.append(("lift", f"limited to {', '.join(limits)}; newest elsewhere: {there}, "
                                      f"vs {p.new} ({p.new_date}) — usable only if not years older and it solves"))
    real = [b for b in p.bundles if b != "(manager)"]
    if len(real) > 1:
        f.append(("overlap", "in bundles " + ", ".join(real)))


# ── report ─────────────────────────────────────────────────────────────────────

FLAG_ORDER = ["archived", "inactive", "yanked", "stale", "gap", "behind", "conda-now", "lift", "pin", "split", "overlap"]
FLAG_TEXT = {
    "archived": "Archived (removed from CRAN)",
    "inactive": "Marked inactive on PyPI",
    "yanked": "Locked version yanked",
    "stale": f"Stale: newest release older than {STALE_DAYS // 365} years",
    "gap": "Platform gaps",
    "behind": f"Behind: lock a major version or >{BEHIND_DAYS} days behind the newest",
    "conda-now": "PyPI-only, but on conda-forge now",
    "lift": "Platform limits that might be lifted",
    "pin": "Pins (still needed?)",
    "split": "Locked at different versions across profiles (each profile solves on its own)",
    "overlap": "In more than one bundle",
}


def esc(s) -> str:
    return str(s).replace("|", "\\|")


def short(vs: set[str]) -> str:
    return ", ".join(sorted(vs, key=vkey)) if vs else "—"


def report(a: dict) -> str:
    pkgs: dict = a["pkgs"]
    rows = sorted(pkgs.values(), key=lambda p: (p.source != "conda-forge", p.source, p.name.lower()))
    plats = gp.PLATFORMS
    n_pkg = sum(1 for p in pkgs.values() if p.source != "system")
    out = [
        "# Package audit",
        "",
        f"Generated {TODAY} by `tools/audit_packages.py` (report only).",
        "",
        f"- {len(a['bundles'])} bundles, {len(a['profiles'])} profiles, {n_pkg} packages "
        f"({sum(p.source == 'conda-forge' for p in rows)} conda-forge, {sum(p.source == 'PyPI-only' for p in rows)} PyPI-only, "
        f"{sum(p.source == 'CRAN' for p in rows)} CRAN), {len(a['apt'])} apt packages in the image, "
        f"{len(a['ext'])} DuckDB extensions, system parts: {', '.join(p.name for p in rows if p.source == 'system')}.",
        f"- `pixi.lock` last changed {git_date('pixi.lock')}; `requirements/locks/` {git_date('requirements/locks')}.",
        f"- Dates: PyPI upload date for pip packages; first conda-forge build of a version otherwise; CRAN publication.",
        "",
        "## Flags",
        "",
    ]
    for fl in FLAG_ORDER:
        hits = [(p, why) for p in rows for k, why in p.flags if k == fl]
        if not hits:
            continue
        out += [f"### {FLAG_TEXT[fl]} ({len(hits)})", ""]
        out += [f"- **{esc(p.name)}** ({p.source}; {', '.join(p.bundles)}): {esc(why)}" for p, why in hits]
        out.append("")
    if not any(p.flags for p in rows):
        out += ["None.", ""]

    out += ["## Packages", "",
            "Locked = `pixi.lock` (all platforms; one version unless they differ). Image = the image's uv locks. "
            "Platforms: ✓ on conda-forge, ✗ missing, · not claimed by any profile with it.", "",
            "| Package | Source | Bundles | Profiles | Locked | Image | Newest | Released | "
            + " | ".join(plats) + " | Flags |",
            "|" + "---|" * (9 + len(plats))]
    for p in rows:
        if p.source in ("CRAN", "system"):
            continue
        locked = short({v for vs in p.locked.values() for v in vs})
        newv = p.new or "?"
        if p.info.get("pypi") and p.source == "conda-forge" and p.info["pypi"] != p.new:
            newv += f" (PyPI {p.info['pypi']})"
        rel = to_date(p.info.get("pypi_date")) or p.new_date
        cells = [("✓" if p.avail.get(pl) else "✗") if pl in p.claimed else "·" for pl in plats]
        name = p.name + (f" ({p.pip})" if p.pip and p.pip != p.name else "") + (f" [{p.channel}]" if p.channel else "")
        flags = ", ".join(sorted({k for k, _ in p.flags}, key=FLAG_ORDER.index))
        out.append(f"| {esc(name)} | {p.source} | {', '.join(p.bundles)} | {', '.join(p.info.get('profiles', []))} "
                   f"| {esc(locked)} | {esc(short(p.image))} | {esc(newv)} | {rel or '?'} | " + " | ".join(cells)
                   + f" | {flags} |")
    out.append("")

    cr = [p for p in rows if p.source == "CRAN"]
    if cr:
        out += ["## R packages from CRAN / r-universe", "",
                "| Package | Bundles | Where | Newest | Published | Archived | Flags |", "|---|---|---|---|---|---|---|"]
        for p in cr:
            c = p.info.get("cran", {})
            out.append(f"| {p.name} | {', '.join(p.bundles)} | {c.get('where', '?')} | {p.new or '?'} | "
                       f"{p.new_date or '?'} | {'yes' if c.get('archived') else 'no'} | "
                       f"{', '.join(sorted({k for k, _ in p.flags}, key=FLAG_ORDER.index))} |")
        out.append("")

    out += ["## Not checked", "",
            "- apt packages (Debian trixie, frozen with the base image): " + ", ".join(a["apt"]),
            "- system parts built by the Dockerfile: " + ", ".join(p.name for p in rows if p.source == "system")
            + " (versions come from trixie, or pins in the Dockerfile)",
            "- DuckDB extensions: " + ", ".join(a["ext"]),
            "- upstream repositories archived on GitHub (needs the GitHub API)", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="write the report here (default: stdout)")
    ap.add_argument("--cache", type=Path, help="JSON cache of lookups (reused when it exists)")
    ap.add_argument("--json", type=Path, help="also write the raw findings as JSON")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)
    cache = Cache(args.cache)
    a = audit(cache, args.workers)
    cache.save()
    text = report(a)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(text)
    if args.json:
        args.json.write_text(json.dumps([{
            "name": p.name, "source": p.source, "pip": p.pip, "bundles": p.bundles,
            "profiles": p.info.get("profiles", []), "locked": {k: sorted(v) for k, v in p.locked.items()},
            "image": sorted(p.image), "newest": p.new, "released": str(p.new_date or ""),
            "pypi": p.info.get("pypi"), "available": p.avail, "claimed": sorted(p.claimed),
            "flags": p.flags} for p in a["pkgs"].values()], indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
