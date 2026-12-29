#!/usr/bin/env python3
"""Generate everything a profile needs from requirements/profiles.toml.

Single source of truth: requirements/profiles.toml — bundles (pip / conda /
system packages + smoke checks) and profiles (a list of bundles). Writes:

    pixi.toml                       one pixi environment per profile
    requirements/<profile>.txt      pip list the image installs (uv locks it)
    requirements/<profile>.system   system parts the Dockerfile builds (grass, saga, r, julia, duckdb, apt:<pkg>)
    requirements/<profile>.cran     R packages installed after the build (both backends)
    requirements/<profile>.duckdb   DuckDB extensions installed after the build (both backends)

Python packages map 1:1 to conda-forge names except for the few listed in
RENAME / PYPI_ONLY.

    gen_pixi.py            write all of them
    gen_pixi.py --check    exit 1 if any is out of date
    gen_pixi.py --stdout   print pixi.toml instead of writing

One pixi environment per profile (pixi names: r+julia -> r-julia), plus the
default environment that runs the geodatalab manager (python -m gdl) and its
tasks:  pixi run gdl  (TUI),  pixi run start | stop | status ...
Stdlib only, so it runs on any host python3 (3.11+).
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
REQ_DIR = ROOT / "requirements"
PROFILES_FILE = REQ_DIR / "profiles.toml"
OUT = ROOT / "pixi.toml"

PYTHON = "3.13.*"  # keep in sync with GDL_PYTHON in gdl/config.py (trixie python3)
PLATFORMS = ["linux-64", "osx-arm64", "win-64"]
# conda-forge packages missing on some platforms: a profile containing one is
# limited to the platforms listed here (found by `pixi lock` failing to solve).
ONLY_ON = {
    "julia": ["linux-64"],
    # conda-forge R outside Linux: no r-lidr / r-rstoolbox on osx-arm64, years-old ones on win-64
    "r-lidr": ["linux-64"],
    "r-rstoolbox": ["linux-64"],
    "r-lasr": ["linux-64", "osx-arm64"],
}

# conda-forge packages missing on some platforms that a profile can do without:
# added only where they exist (unlike ONLY_ON, the profile keeps all platforms)
TARGET_ONLY = {
    # win-64 has chafa since 2026 but it pins an older libjxl/pcre2/libglib than any gdal there (2026-12-24)
    "chafa": ["linux-64", "osx-arm64"],  # viewinline falls back to a message without it
    "duckdb-cli": ["linux-64", "osx-arm64"],  # no win-64 build; Python duckdb + extensions still work there
}

# The manager (gdl/ package): default environment + tasks
MANAGER = ["textual", "tomli-w", "psutil"]
# Clipboard tool for "Copy URL": VTE terminals (GNOME/Mint) ignore OSC 52
MANAGER_LINUX = ["xclip"]
TASKS = {
    "gdl": "python -m gdl",
    "start": "python -m gdl start",
    "stop": "python -m gdl stop",
    "restart": "python -m gdl restart",
    "status": "python -m gdl status",
    "url": "python -m gdl url",
    "open": "python -m gdl open",
    "build": "python -m gdl build",
    "lock": "python -m gdl lock",
    "logs": "python -m gdl logs",
    "shell": "python -m gdl shell",
    "render": "python -m gdl render",
    "export": "python -m gdl export",
    "import": "python -m gdl import",
    "test": "python -m unittest discover -s tests -v",
}

# pip name (normalised) -> conda-forge name
RENAME = {
    "pdal": "python-pdal",
    "matplotlib": "matplotlib-base",  # headless: skip the Qt/PySide6 GUI backend
    "psycopg2-binary": "psycopg2",    # conda-forge builds it against its own libpq
    "lazrs": "lazrs-python",
    "cf-xarray": "cf_xarray",
}
# Not on conda-forge: installed from PyPI by pixi (uv) inside the env
PYPI_ONLY = {
    "whitebox-workflows",
    "pyforestscan",
    "viewinline",
    "standard-mailcap",
}


def env_name(profile: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", profile.lower())


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def load() -> tuple[dict, dict]:
    """(bundles, profiles) from profiles.toml; profiles keep the file's order."""
    data = tomllib.loads(PROFILES_FILE.read_text(encoding="utf-8"))
    bundles, profiles = data.get("bundle", {}), data.get("profile", {})
    for name, prof in profiles.items():
        for b in prof.get("bundles", []):
            if b not in bundles:
                sys.exit(f"gen_pixi.py: profile {name!r} uses unknown bundle {b!r}")
            for need in bundles[b].get("needs", []):
                if need not in prof["bundles"]:
                    sys.exit(f"gen_pixi.py: profile {name!r} has bundle {b!r}, which needs {need!r}")
    return bundles, profiles


def shared(profiles: dict) -> dict:
    """Profiles in the shared pixi.toml / images (not own_env ones: desktop apps)."""
    return {k: v for k, v in profiles.items() if not v.get("own_env")}


def collect(bundles: dict, profile: dict, key: str) -> list[str]:
    """One field of every bundle of a profile, in order, without repeats."""
    out: list[str] = []
    for b in profile.get("bundles", []):
        out += [x for x in bundles[b].get(key, []) if x not in out]
    return out


def split_name(spec: str) -> tuple[str, str]:
    m = re.match(r"([A-Za-z0-9_.\-]+)(.*)", spec)
    if not m:
        raise ValueError(f"cannot parse requirement {spec!r}")
    return m.group(1), m.group(2).strip()


def key(name: str) -> str:
    """TOML key: bare when it can be, quoted otherwise (r-data.table would be a dotted key)."""
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else f'"{name}"'


def conda_dep(name: str, rest: str, channel: str = "") -> str:
    """name + conda match-spec tail ('', '>=1', '=1.2', '=*=cpu*') -> TOML line."""
    name = key(name)
    if channel:
        ver = rest.lstrip("=").replace("==", "") or "*"
        return f'{name} = {{ version = "{ver}", channel = "{channel}" }}'
    if rest.startswith("=") and not rest.startswith("=="):
        parts = rest[1:].split("=", 1)
        ver = parts[0] or "*"
        if len(parts) == 2:
            return f'{name} = {{ version = "{ver}", build = "{parts[1]}" }}'
        return f'{name} = "{ver}"'
    return f'{name} = "{rest.replace("==", "") or "*"}"'


def resolve(bundles: dict, names: list[str], extras: list[str] = ()) -> tuple[dict, dict, dict, list[str], list[str]]:
    """pixi dependencies of a list of bundles (+ extra specs: conda match specs, or
    "pypi:<requirement>"): (conda {name: TOML line}, {platform: [TOML lines]} for
    TARGET_ONLY packages, pypi {name: TOML line}, platforms, extra channels)."""
    conda: dict[str, str] = {}
    pypi: dict[str, str] = {}
    channels: list[str] = []
    for b in names:
        ch = bundles[b].get("channel")
        for entry in bundles[b].get("conda", []):
            name, rest = split_name(entry)
            if ch or name not in conda:
                conda[name] = conda_dep(name, rest, ch)
        if ch and ch not in channels:
            channels.append(ch)
    for spec in collect(bundles, {"bundles": names}, "pip"):
        raw, rest = split_name(spec)
        name = norm(raw)
        if name in PYPI_ONLY:
            pypi[name] = f'{key(name)} = "{rest or "*"}"'
        else:
            cname = RENAME.get(name, name)
            conda[cname] = conda_dep(cname, rest)
    plats = [p for p in PLATFORMS if all(p in ONLY_ON[n] for n in conda if n in ONLY_ON)]
    only = {n: conda.pop(n) for n in list(conda) if n in TARGET_ONLY}
    targets = {p: deps for p in plats if (deps := [d for n, d in only.items() if p in TARGET_ONLY[n]])}
    for spec in extras:  # as asked: never platform-split
        if spec.startswith("pypi:"):
            raw, rest = split_name(spec[5:])
            pypi[norm(raw)] = f'{key(norm(raw))} = "{rest or "*"}"'
        else:
            name, rest = split_name(spec)
            only.pop(name, None)
            for deps in targets.values():
                deps[:] = [d for d in deps if not d.startswith((f"{key(name)} =",))]
            conda[name] = conda_dep(name, rest)
    targets = {p: d for p, d in targets.items() if d}
    return conda, targets, pypi, plats, channels


def render() -> str:
    bundles, profiles = load()
    lines = [
        "# GENERATED by envs/pixi/gen_pixi.py from requirements/profiles.toml",
        "# — do not edit; regenerate + re-lock: pixi run lock",
        "#",
        "# Manager:  pixi run gdl        Jupyter directly:  pixi run -e lab jupyter lab",
        "",
        "[workspace]",
        'name = "geodatalab"',
        'channels = ["conda-forge"]',
        "platforms = [" + ", ".join(f'"{p}"' for p in PLATFORMS) + "]",
        "",
        "[dependencies]",
        f'python = "{PYTHON}"',
        'pip = "*"',
    ]
    lines += ["", "[feature.manager.dependencies]", *(f'{m} = "*"' for m in MANAGER)]
    lines += ["", "[feature.manager.target.linux-64.dependencies]", *(f'{m} = "*"' for m in MANAGER_LINUX)]
    lines += ["", "[feature.manager.tasks]", *(f'{k} = "{v}"' for k, v in TASKS.items())]
    envs = ['default = { features = ["manager"] }']
    for profile, prof in shared(profiles).items():
        feat = env_name(profile)
        conda, targets, pypi, plats, chans = resolve(bundles, prof.get("bundles", []))
        if chans:
            sys.exit(f"gen_pixi.py: profile {profile!r} needs channel(s) {chans}: make it own_env")
        if plats != PLATFORMS:
            lines += ["", f"[feature.{feat}]", "platforms = [" + ", ".join(f'"{p}"' for p in plats) + "]"]
        lines += ["", f"[feature.{feat}.dependencies]", *conda.values()]
        for plat, deps in targets.items():
            lines += ["", f"[feature.{feat}.target.{plat}.dependencies]", *deps]
        if pypi:
            lines += ["", f"[feature.{feat}.pypi-dependencies]", *pypi.values()]
        envs.append(f'{feat} = {{ features = ["{feat}"] }}')
    lines += ["", "[environments]", *envs, ""]
    return "\n".join(lines)


HEADER = "# GENERATED from requirements/profiles.toml by envs/pixi/gen_pixi.py — do not edit\n"


def outputs() -> dict[Path, str]:
    """Every generated file and its content."""
    bundles, profiles = load()
    files = {OUT: render()}
    for profile, prof in shared(profiles).items():
        desc = f"# {profile}: {prof.get('description', '')}\n"
        files[REQ_DIR / f"{profile}.txt"] = HEADER + desc + "".join(f"{p}\n" for p in collect(bundles, prof, "pip"))
        files[REQ_DIR / f"{profile}.system"] = "".join(f"{p}\n" for p in collect(bundles, prof, "system"))
        files[REQ_DIR / f"{profile}.cran"] = "".join(f"{p}\n" for p in collect(bundles, prof, "cran"))
        files[REQ_DIR / f"{profile}.duckdb"] = "".join(f"{p}\n" for p in collect(bundles, prof, "duckdb"))
    return files


def main(argv: list[str]) -> int:
    if "--stdout" in argv:
        print(render(), end="")
        return 0
    files = outputs()
    if "--check" in argv:
        return int(any(not p.exists() or p.read_text(encoding="utf-8") != t for p, t in files.items()))
    for path, text in files.items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
