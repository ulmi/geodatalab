"""Service templates: ready-made containers (PostGIS, ...) described in TOML.

Built-in templates live in templates/, your own in templates.d/ (gitignored;
a file there with the same name replaces the built-in one).
"""
from __future__ import annotations

import re
import tomllib
from datetime import datetime
from pathlib import Path

from dataclasses import dataclass, field

import tomli_w

from .config import ROOT, GdlError

MARKER = "geodatalab-service.toml"   # in a service's own data folder, next to data/


@dataclass
class Template:
    key: str
    name: str
    description: str = ""
    port: int = 0                     # port inside the container
    images: dict[str, str] = field(default_factory=dict)   # variant -> image; first = default
    env: dict[str, str] = field(default_factory=dict)
    secrets: list[str] = field(default_factory=list)
    volume: str = ""                  # persistent data path inside the container
    volume_since: dict[str, str] = field(default_factory=dict)  # major version -> another data path
    versions: list[str] = field(default_factory=list)          # {version} in images; first = default
    version_label: str = ""           # "PostgreSQL {0} · PostGIS {1}": the version split at "-"
    shm_size: str = ""
    health: str = ""                  # shell command; exit 0 = healthy
    shell: list[str] = field(default_factory=lambda: ["sh"])
    url: str = ""

    def fill(self, text: str, env: dict[str, str], **extra) -> str:
        """Replace {ENV_VAR} / {host} / {port} placeholders; unknown ones stay as is."""
        values = {**env, **{k: str(v) for k, v in extra.items()}}
        return text.format_map(_Keep(values))

    def image_for(self, variant: str = "", version: str = "") -> str:
        img = self.images[variant or next(iter(self.images))]
        return img.replace("{version}", version or (self.versions[0] if self.versions else "latest"))

    def volume_for(self, image: str) -> str:
        """Where the data lives inside the container for this image (PostgreSQL 18+: one level up)."""
        major, path = image_major(image), self.volume
        for since, p in sorted(self.volume_since.items(), key=lambda kv: int(kv[0])):
            if major is not None and major >= int(since):
                path = p
        return path

    def label(self, version: str) -> str:
        if not self.version_label:
            return version
        try:
            return self.version_label.format(*version.split("-"))
        except IndexError:
            return version


class _Keep(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def load() -> dict[str, Template]:
    found: dict[str, Template] = {}
    for folder in (ROOT / "templates", ROOT / "templates.d"):
        for f in sorted(folder.glob("*.toml")) if folder.is_dir() else []:
            raw = tomllib.loads(f.read_text(encoding="utf-8"))
            if not raw.get("images"):
                raise GdlError(f"Template {f.name}: needs an [images] table.")
            found[f.stem] = Template(key=f.stem, **raw)
    return found


def get(key: str) -> Template:
    try:
        return load()[key]
    except KeyError:
        raise GdlError(f"No template '{key}' (in templates/ or templates.d/).") from None


def image_major(image: str) -> int | None:
    """Leading number of an image's tag: docker.io/postgis/postgis:18-3.7-alpine -> 18."""
    tag = image.rsplit("/", 1)[-1].partition(":")[2]
    m = re.match(r"(\d+)", tag)
    return int(m.group(1)) if m else None


# ── a service's data in a folder of yours ─────────────────────────────────────
# <folder>/data/ is mounted into the container; <folder>/geodatalab-service.toml remembers the
# template, the image's major version and the credentials, so a new workbench pointed at the
# folder gets the same database back (the data dir itself belongs to the container's user:
# geodatalab can't look inside it).

def read_marker(folder: str | Path) -> dict | None:
    try:
        return tomllib.loads((Path(folder).expanduser() / MARKER).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None


def folder_state(folder: str | Path, template: str, image: str) -> tuple[str, str]:
    """What a database folder holds, for the wizard: (kind, message). kind: "" = nothing to
    say, "new", "reuse", "mismatch", "foreign"."""
    f = Path(folder).expanduser()
    if not str(folder).strip():
        return "", ""
    m = read_marker(f)
    if m:
        if m.get("template") != template:
            return "foreign", f"This folder holds a '{m.get('template')}' service, not this one."
        user = m.get("env", {}).get("POSTGRES_USER") or next(iter(m.get("env", {}).values()), "")
        have, want = m.get("major"), image_major(image)
        if have and want and have != want:
            return "mismatch", (f"The database here is version {have} and can't be opened by {want}. Pick a "
                                f"{have} version, or use another folder for a fresh database.")
        return "reuse", f"Found a database here (version {have or '?'}{f', user {user}' if user else ''}): it will be used again, password and all."
    if f.is_dir() and any(f.iterdir()):
        return "foreign", "This folder isn't empty and has no geodatalab database in it. Use an empty or new folder."
    return "new", "A new database goes here. It stays when the workbench is deleted: point a new workbench at it to get it back."


def prepare_folder(inst, t: Template) -> Path:
    """Before a start: make <folder>/data, refuse a major version that doesn't fit the data,
    and (re)write the marker with this workbench's image and credentials."""
    f = Path(inst.storage).expanduser()
    m = read_marker(f)
    if m and m.get("template") not in (None, inst.template):
        raise GdlError(f"{f} holds a '{m.get('template')}' service, not '{inst.template}'.")
    have, want = (m or {}).get("major"), image_major(inst.image)
    if have and want and have != want:
        raise GdlError(f"The database in {f} is version {have}; the image {inst.image} is version {want}, which "
                       f"can't open it. Set a {have} image again (Settings → Image), or use another folder for a "
                       "fresh database. To carry the data over: pg_dumpall from this one, restore into the new one.")
    (f / "data").mkdir(parents=True, exist_ok=True)
    doc = {"template": inst.template, "image": inst.image, "major": have or want or 0,
           "created": (m or {}).get("created") or datetime.now().isoformat(timespec="seconds"),
           "env": dict(inst.env)}
    path = f / MARKER
    path.write_text(f"# geodatalab: the database of a '{inst.template}' service (workbench '{inst.name}').\n"
                    "# Point a new workbench at this folder to use it again (wizard: Database folder).\n"
                    + tomli_w.dumps(doc), encoding="utf-8")
    try:
        path.chmod(0o600)  # it holds the password
    except OSError:
        pass
    return f
