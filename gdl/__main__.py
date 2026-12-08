"""geodatalab manager.   pixi run gdl  → TUI.   pixi run gdl <command>  → scripting.

    start | stop | restart | status | url | open | logs | shell | update
    build [--profile P] [--no-cache]   clean [--images]
    lock              re-solve this instance's env to the latest versions (only this instance)
    lock PROFILE ...  re-solve those profiles in the checkout's pixi.lock / image locks
                      (the versions new instances start from)
    render   (regenerate .gdl/<instance>/compose.data.yml, used by .devcontainer)
    export [FILE] [--label TEXT]          the instance's env as a recipe (default ~/<instance>.gdlenv.toml)
    import FILE [--name N] [--workspace DIR] [--data NAME=PATH ...]   a new instance from a recipe
    rename NEW        give the instance another name (stopped workbenches)
    duplicate NEW     a new instance with the same settings and packages
    search TERM       find conda-forge packages (part of a name, or a pattern: geo*)
    snapshot [--label TEXT]   keep the env as it is now (pixi); history lists the snapshots
    restore ID [--no-build]   go back to a snapshot
    app [LABEL]       open the instance's GUI app (installs its env the first time)
    menu [--remove]   add the GUI app to the desktop's app menu (Linux), or take it out
    packages [--bundles=LIST] [--extras=SPECS] [--reset] [--no-build]   pixi: the bundles + extra
             packages of the instance (no option: show them). LIST = all bundles (a,b,c) or
             changes (+gis,-maps); SPECS = conda-forge specs or pypi:<req>, space-separated
Any command takes -i NAME for a named instance (or GDL_INSTANCE=NAME). Without
it: "default" if there is one, else the only instance.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import webbrowser

from .config import PROFILES, GdlError, Settings, migrate_legacy
from .render import service_urls, write_fragment

COMMANDS = ["start", "stop", "restart", "status", "url", "open", "logs", "shell",
            "update", "build", "lock", "clean", "render", "export", "import", "packages", "app", "menu",
            "snapshot", "history", "restore", "search", "rename", "duplicate"]


def say(msg: str, color: str = "32") -> None:
    tag = f"\033[{color}m[geodatalab]\033[0m" if sys.stdout.isatty() else "[geodatalab]"
    print(f"{tag} {msg}", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gdl", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--instance", default=os.environ.get("GDL_INSTANCE"))
    ap.add_argument("command", nargs="?", choices=COMMANDS)
    ap.add_argument("args", nargs="*")
    ap.add_argument("--profile", choices=list(PROFILES))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--images", action="store_true", help="clean: also remove all geodatalab images")
    ap.add_argument("--label", default="", help="export, snapshot: a note stored with it")
    ap.add_argument("--name", help="import: instance name (default: the recipe's)")
    ap.add_argument("--workspace", help="import: workspace folder (default ~/geodatalab)")
    ap.add_argument("--data", action="append", default=[], metavar="NAME=PATH",
                    help="import: path for a data folder named in the recipe (repeatable)")
    ap.add_argument("--bundles", help="packages: all bundles (a,b) or changes (+a,-b)")
    ap.add_argument("--extras", help="packages: extra packages, space-separated ('' = none)")
    ap.add_argument("--reset", action="store_true", help="packages: back to the profile's bundles")
    ap.add_argument("--no-build", action="store_true", help="packages, restore: change the env files only, build later")
    ap.add_argument("--remove", action="store_true", help="menu: take the entry out of the app menu")
    a = ap.parse_args(argv)

    if sys.platform == "win32":
        os.system("")  # enable ANSI colours in the Windows console
    if migrate_legacy():
        say("Converted .geodatalab to geodatalab.toml (old files kept as *.bak).", "33")

    if a.command is None:
        from .tui import GeodatalabApp
        GeodatalabApp(instance=a.instance or "default").run()
        return 0
    try:
        return run(a)
    except GdlError as e:
        say(str(e), "31")
        return 1
    except KeyboardInterrupt:
        return 130


def pick_instance(settings: Settings, wanted: str | None) -> str:
    """-i / GDL_INSTANCE, else "default", else the only instance there is."""
    if wanted:
        return wanted
    names = settings.names() if settings.exists else []
    if "default" in names or not names:
        return "default"
    if len(names) == 1:
        return names[0]
    raise GdlError(f"Several instances ({', '.join(names)}): pick one with -i NAME.")


def run(a: argparse.Namespace) -> int:
    from .backends import Container, backend_for
    settings = Settings()
    if a.command == "search":  # needs no instance
        from .packages import search
        if not a.args:
            raise GdlError("Usage: gdl search TERM")
        found = search(" ".join(a.args))
        for name, version, subdir in found[:100]:
            print(f"{name:32} {version:14} {subdir}")
        say(f"{len(found)} found" + (" (first 100 shown)" if len(found) > 100 else "") if found else "Nothing found.")
        return 0 if found else 1
    if a.command == "import":  # makes an instance: needs none picked
        return import_cmd(settings, a)
    inst = settings.get(pick_instance(settings, a.instance))
    if a.command == "render":  # also used by .devcontainer's initializeCommand
        say(f"Rendered {write_fragment(inst, service_urls(settings, internal=True))}")
        try:  # the fragment joins the shared network: make sure it exists
            Container(settings, inst).ensure_network()
        except GdlError:
            pass  # no container runtime here
        return 0
    if not settings.exists:
        raise GdlError("No geodatalab.toml yet. Run `pixi run gdl` to set up, "
                       "or copy geodatalab.example.toml.")
    be = backend_for(settings, inst)
    out = print
    from . import backends
    shown: dict[str, int] = {}

    def cli_progress(done: int, total: int, what: str) -> None:  # a line every 10 %
        if total > 0 and (step := done * 10 // total) > shown.get(what, -1):
            shown[what] = step
            say(f"{what}: {step * 10}% ({done}/{total})", "36")
    backends.progress_hook = cli_progress
    match a.command:
        case "start":
            be.start(out)
            if inst.frontend != "none" and be.is_running():
                say(be.url(), "34")
        case "stop":
            be.stop(out)
        case "restart":
            be.restart(out)
        case "url":
            say(be.url() if be.is_running() else "Not running.", "34")
        case "open":
            if not be.is_running():
                raise GdlError("Not running. Start it first.")
            webbrowser.open(be.url())
        case "status":
            state = "running" if be.is_running() else "stopped"
            if inst.is_service:
                rows = [("Instance", inst.name), ("Service", f"{inst.template} ({inst.image})"),
                        ("Port", inst.port), ("State", f"{state} {be.health()}".strip()),
                        ("Address", be.url())]
            else:
                rows = [("Instance", inst.name), ("Backend", f"{inst.backend} ({be.label()})"),
                        ("Profile", inst.profile), ("Front end", inst.frontend),
                        ("Port", inst.port if inst.needs_port else "—"),
                        ("Workspace", inst.workspace or "not set"),
                        ("State", f"{state} {be.health()}".strip())]
            for k, v in rows:
                print(f"{k + ':':11}{v}")
            for d in inst.data:
                print(f"{'Data:':11}{d.name} -> {d.path}{'  (ro)' if d.ro else ''}")
            for line in be.status():
                print(line)
            if state == "running" and inst.frontend != "none" and not inst.is_service:
                say(be.url(), "34")
        case "logs":
            be.logs(out, threading.Event())
        case "shell":
            argv, env, cwd = be.shell()
            return subprocess.call(argv, env=env, cwd=cwd)
        case "build":
            be.build(out, profile=a.profile, no_cache=a.no_cache)
        case "lock":
            be.lock(out, a.args or None, repo=bool(a.args))
        case "update":
            be.update(out)
        case "export":
            from pathlib import Path
            from .recipe import export_recipe
            path = export_recipe(inst, Path(a.args[0]) if a.args else Path.home(), a.label)
            say(f"Exported the env of '{inst.name}' to {path}")
        case "rename" | "duplicate":
            from . import manage
            if not a.args:
                raise GdlError(f"Usage: gdl -i NAME {a.command} NEW")
            if a.command == "rename":
                manage.rename(settings, inst.name, a.args[0], out)
            elif manage.duplicate(settings, inst.name, a.args[0]):
                say(f"'{a.args[0]}' is a copy of '{inst.name}'. Build it: pixi run gdl -i {a.args[0]} build")
            else:
                say(f"'{a.args[0]}' is a copy of '{inst.name}'.")
        case "snapshot":
            from . import snapshots
            snap = snapshots.take(settings, inst, a.label)
            say(f"Snapshot {snap.id} of '{inst.name}' taken.")
        case "history":
            from . import snapshots
            for s in snapshots.listing(inst):
                print(f"{s.id}  {s.recipe.settings.get('profile', '?'):14} {s.recipe.label}")
        case "restore":
            from . import snapshots
            if not a.args:
                raise GdlError("Usage: gdl restore ID   (ids: gdl history)")
            snapshots.restore(settings, inst, a.args[0], out, build=not a.no_build)
        case "packages":
            return packages_cmd(settings, inst, a)
        case "app":
            be.launch(out, a.args[0] if a.args else None)
        case "menu":
            if a.remove:
                be.remove_from_menu(out)
            else:
                be.add_to_menu(out, a.args[0] if a.args else None)
        case "clean":
            try:
                yes = input(f"Remove {inst.backend} resources of '{inst.name}'"
                            f"{' and ALL geodatalab images' if a.images else ''}? [y/N] ").lower() == "y"
            except EOFError:  # no terminal (script, pipe without input): never remove unasked
                print()
                say("Not removed: no answer (run it in a terminal, or pipe in 'y').", "33")
                return 1
            if yes:
                be.clean(out, images=a.images)
    return 0


def packages_cmd(settings: Settings, inst, a: argparse.Namespace) -> int:
    from . import packages as pk
    picked, extras = pk.current(inst)
    if a.bundles is None and a.extras is None and not a.reset:
        for b in pk.bundles():
            print(f"{'[x]' if b in picked else '[ ]'} {b:14} {pk.describe(b)}")
        print(f"extras: {' '.join(extras) or '(none)'}")
        return 0
    if a.reset:
        from .config import profile_info
        picked, extras = list(profile_info(inst.profile).get("bundles", [])), []
    if a.bundles is not None:
        items = [x.strip() for x in a.bundles.split(",") if x.strip()]
        if items and all(x[0] in "+-" for x in items):
            picked = [b for b in picked if f"-{b}" not in items] + [x[1:] for x in items if x[0] == "+"]
        else:
            picked = items
    if a.extras is not None:
        extras = pk.parse_extras(a.extras)
    if pk.apply(settings, inst, picked, extras, print, build=not a.no_build):
        say(f"Packages of '{inst.name}' changed." + (" Build to install them." if a.no_build else ""))
    return 0


def import_cmd(settings: Settings, a: argparse.Namespace) -> int:
    from pathlib import Path
    from .recipe import Recipe, import_recipe
    if not a.args:
        raise GdlError("Usage: gdl import FILE [--name N] [--workspace DIR] [--data NAME=PATH ...]")
    r = Recipe.load(Path(a.args[0]).expanduser())
    paths = dict(d.split("=", 1) for d in a.data if "=" in d)
    name = a.name or r.name
    inst = import_recipe(settings, r, name, a.workspace or str(Path.home() / "geodatalab"), paths)
    say(f"Created '{name}' from the recipe ({r.summary()}).")
    from .recipe import profile_note
    if note := profile_note(r.settings.get("profile", "")):
        say(note, "33")
    for d in r.data:
        if d["name"] not in paths:
            say(f"Data folder '{d['name']}' skipped (no --data {d['name']}=PATH); add it later in the Data tab.", "33")
    say(f"Build it: pixi run gdl -i {name} build", "34")
    return 0


if __name__ == "__main__":
    sys.exit(main())
