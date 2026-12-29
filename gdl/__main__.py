"""geodatalab manager.   pixi run gdl  → TUI.   pixi run gdl <command>  → scripting.

    start | stop | restart | status | url | open | logs | shell | update
    exec -- CMD [ARGS...]   run CMD in the workbench like its shell (workspace, data/<name>, GDL_*),
                      stdin passed through, its exit code returned: exec -- python make.py,
                      exec -- bash -s < script.sh
                      --timeout S: stopped after S seconds (exit 124); --json: the result as JSON
                      (exit_code, stdout, stderr, seconds, timed_out, truncated, warnings)
    list | info | monitor   every workbench with its state · what a workbench has (packages, data
                      folders, services, last build) · its CPU, memory and processes now
    --json            on list, status, url, info, monitor, exec: JSON on stdout (errors: {"error": ...}).
                      Shapes and rules for scripts and coding agents: AGENTS.md
    build [--profile P] [--no-cache]   clean [--images]
    lock              re-solve this workbench's env to the latest versions (only this workbench)
    lock PROFILE ...  re-solve those profiles in the checkout's pixi.lock / image locks
                      (the versions new workbenches start from)
    render   (regenerate .gdl/<workbench>/compose.data.yml, used by .devcontainer)
    export [FILE] [--label TEXT]          the workbench's env as a recipe (default ~/<workbench>.gdlenv.toml)
    import FILE [--name N] [--workspace DIR] [--data NAME=PATH ...]   a new workbench from a recipe
    rename NEW        give the workbench another name (stopped workbenches)
    duplicate NEW     a new workbench with the same settings and packages
    search TERM       find conda-forge packages (part of a name, or a pattern: geo*)
    snapshot [--label TEXT]   keep the env as it is now (pixi); history lists the snapshots
    restore ID [--no-build]   go back to a snapshot
    history           everything that changed: packages (with what moved), settings, data folders, snapshots
    undo ID [--no-build]      go back to the env from before a package change (ids: history)
    app [LABEL]       open the workbench's GUI app (installs its env the first time)
    menu [--remove]   add the GUI app to the desktop's app menu (Linux), or take it out
    self-update [--check]   update geodatalab itself (git fast-forward); says which workbenches
                      need a Build or Lock afterwards. --check: only look
    packages [--bundles=LIST] [--extras=SPECS] [--reset] [--no-build]   pixi: the bundles + extra
             packages of the workbench (no option: show them). LIST = all bundles (a,b,c) or
             changes (+gis,-maps); SPECS = conda-forge specs or pypi:<req>, space-separated
Any command takes -w NAME for a named workbench (or GDL_WORKBENCH=NAME). Without
it: "default" if there is one, else the only workbench.
"""
from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys
import threading
import time
import webbrowser

from .config import PROFILES, GdlError, Settings, migrate_legacy
from .render import service_urls, write_fragment

COMMANDS = ["start", "stop", "restart", "status", "url", "open", "logs", "shell", "exec", "list", "info", "monitor",
            "update", "build", "lock", "clean", "render", "export", "import", "packages", "app", "menu",
            "snapshot", "history", "restore", "undo", "search", "rename", "duplicate", "self-update"]


JSON_COMMANDS = ("list", "status", "url", "info", "monitor", "exec")


def say(msg: str, color: str = "32") -> None:
    tag = f"\033[{color}m[geodatalab]\033[0m" if sys.stdout.isatty() else "[geodatalab]"
    print(f"{tag} {msg}", flush=True)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    # exec: everything after the first "--" is the command, untouched by argparse (its own -c, -i ...)
    cut = argv.index("--") if "--" in argv else len(argv)
    argv, command = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(prog="gdl", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-w", "--workbench", default=os.environ.get("GDL_WORKBENCH") or os.environ.get("GDL_INSTANCE"))
    ap.add_argument("-i", "--instance", dest="workbench", default=argparse.SUPPRESS, help=argparse.SUPPRESS)  # before v0.6
    ap.add_argument("command", nargs="?", choices=COMMANDS)
    ap.add_argument("args", nargs="*")
    ap.add_argument("--profile", choices=list(PROFILES))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--images", action="store_true", help="clean: also remove all geodatalab images")
    ap.add_argument("--label", default="", help="export, snapshot: a note stored with it")
    ap.add_argument("--name", help="import: workbench name (default: the recipe's)")
    ap.add_argument("--workspace", help="import: workspace folder (default ~/geodatalab-work)")
    ap.add_argument("--data", action="append", default=[], metavar="NAME=PATH",
                    help="import: path for a data folder named in the recipe (repeatable)")
    ap.add_argument("--bundles", help="packages: all bundles (a,b) or changes (+a,-b)")
    ap.add_argument("--extras", help="packages: extra packages, space-separated ('' = none)")
    ap.add_argument("--reset", action="store_true", help="packages: back to the profile's bundles")
    ap.add_argument("--no-build", action="store_true", help="packages, restore: change the env files only, build later")
    ap.add_argument("--remove", action="store_true", help="menu: take the entry out of the app menu")
    ap.add_argument("--check", action="store_true", help="self-update: only look for a new version")
    ap.add_argument("--json", action="store_true", help=f"output as JSON: {', '.join(JSON_COMMANDS)}")
    ap.add_argument("--timeout", type=float, metavar="S", help="exec: stop the command after S seconds (exit 124)")
    a = ap.parse_args(argv)
    a.command_argv = command if a.command == "exec" else []
    if command and a.command != "exec":
        ap.error("'--' is for exec: gdl exec -- COMMAND [ARGS...]")
    if a.json and a.command not in JSON_COMMANDS:
        ap.error(f"--json is for {', '.join(JSON_COMMANDS)}")
    if a.timeout is not None and (a.command != "exec" or a.timeout <= 0):
        ap.error("--timeout is for exec, in seconds > 0")

    if sys.platform == "win32":
        os.system("")  # enable ANSI colours in the Windows console
    if migrate_legacy():
        say("Converted .geodatalab to geodatalab.toml (old files kept as *.bak).", "33")

    if a.command is None:
        return tui(a.workbench or "default")
    try:
        return run(a)
    except GdlError as e:
        if a.json:  # stdout stays parseable: the error as JSON, the message on stderr too
            import json
            print(json.dumps({"error": str(e)}))
            print(f"[geodatalab] {e}", file=sys.stderr)
        else:
            say(str(e), "31")
        return 1
    except KeyboardInterrupt:
        return 130


def tui(workbench: str) -> int:
    from .tui import GeodatalabApp
    app = GeodatalabApp(workbench=workbench)
    app.run()
    if app.stop_on_exit:  # after the TUI: the terminal shows it (unless it closed: SIGHUP)
        from .manage import stop_all

        def out(line: str) -> None:
            try:
                say(line)
            except OSError:  # no terminal any more
                pass
        stop_all(Settings(), app.stop_on_exit, out)
    if app.restart:  # after a geodatalab update: the new code, in a fresh process
        from .config import ROOT
        os.chdir(ROOT)
        os.execv(sys.executable, [sys.executable, "-m", "gdl", "-w", app.current])
    return 0


def pick_workbench(settings: Settings, wanted: str | None) -> str:
    """-w / GDL_WORKBENCH, else "default", else the only workbench there is."""
    if wanted:
        return wanted
    names = settings.names() if settings.exists else []
    if "default" in names or not names:
        return "default"
    if len(names) == 1:
        return names[0]
    raise GdlError(f"Several workbenches ({', '.join(names)}): pick one with -w NAME.")


def run(a: argparse.Namespace) -> int:
    from .backends import Container, backend_for
    settings = Settings()
    if a.command == "search":  # needs no workbench
        from .packages import search
        if not a.args:
            raise GdlError("Usage: gdl search TERM")
        found = search(" ".join(a.args))
        for name, version, subdir in found[:100]:
            print(f"{name:32} {version:14} {subdir}")
        say(f"{len(found)} found" + (" (first 100 shown)" if len(found) > 100 else "") if found else "Nothing found.")
        return 0 if found else 1
    if a.command == "list":  # every workbench: needs none picked
        from .report import dumps, summary
        rows = [summary(settings, settings.get(n)) for n in (settings.names() if settings.exists else [])]
        if a.json:
            print(dumps(rows))
        else:
            for r in rows:
                kind = r["template"] if r["kind"] == "service" else r["backend"]
                print(f"{r['name']:20} {kind:10} {str(r['port'] or '—'):6} {r['state']}")
        return 0
    if a.command == "import":  # makes a workbench: needs none picked
        return import_cmd(settings, a)
    if a.command == "self-update":
        return self_update_cmd(settings, a.check)
    inst = settings.get(pick_workbench(settings, a.workbench))
    if a.command == "render":  # also used by .devcontainer's initializeCommand
        say(f"Rendered {write_fragment(inst, service_urls(settings, internal=True))}")
        try:  # the fragment joins the shared network: make sure it exists
            Container(settings, inst).ensure_network()
        except GdlError:
            pass  # no container runtime here
        return 0
    if not settings.exists:
        raise GdlError("No workbenches yet. Open the manager (`gdl`, or `pixi run gdl` in the "
                       "checkout) and press n to make one.")
    be = backend_for(settings, inst)
    out = print
    from . import backends
    shown: dict[str, int] = {}

    def cli_progress(done: int, total: int, what: str) -> None:  # a line every 10 %
        if total > 0 and (step := done * 10 // total) > shown.get(what, -1):
            shown[what] = step
            say(f"{what}: {step * 10}% ({done}/{total})", "36")
    backends.progress_hook = cli_progress
    from . import journal  # History: what an env-changing command changed, with an undo point
    title = {"build": "Build", "update": "Update", "app": "Open app", "restore": "Restore a snapshot",
             "packages": "Packages", "lock": None if a.args else "Lock"}.get(a.command)
    with journal.env_change(settings, inst.name, title, out) if title else contextlib.nullcontext():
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
                if a.json:
                    import json
                    running = be.is_running()
                    print(json.dumps({"url": (be.url() or None) if running else None, "running": running}))
                else:
                    say(be.url() if be.is_running() else "Not running.", "34")
            case "open":
                if not be.is_running():
                    raise GdlError("Not running. Start it first.")
                webbrowser.open(be.url())
            case "status" if a.json:
                from . import report
                print(report.dumps(report.summary(settings, inst, be)))
            case "status":
                state = "running" if be.is_running() else "stopped"
                if inst.is_service:
                    rows = [("Workbench", inst.name), ("Service", f"{inst.template} ({inst.image})"),
                            ("Port", inst.port), ("State", f"{state} {be.health()}".strip()),
                            ("Address", be.url())]
                else:
                    rows = [("Workbench", inst.name), ("Backend", f"{inst.backend} ({be.label()})"),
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
            case "exec":
                argv = a.command_argv or a.args
                from . import report
                if a.json:
                    result = report.exec_json(be, argv, a.timeout)
                    print(report.dumps(result))
                    return result["exit_code"]
                if a.timeout:
                    if w := report.ro_warning(inst):
                        print(f"[geodatalab] {w}", file=sys.stderr)
                    return report.exec_timeout(be, argv, a.timeout)
                return be.exec(argv)
            case "info":
                from . import report
                d = report.info(settings, inst)
                if a.json:
                    print(report.dumps(d))
                else:
                    for k, v in d.items():
                        print(f"{k + ':':13}{v if not isinstance(v, (dict, list)) else report.dumps(v)}")
            case "monitor":
                from . import report
                d = report.monitor(settings, inst)
                if a.json:
                    print(report.dumps(d))
                else:
                    from .monitor import human
                    print(f"CPU {d['cpu_pct']} % of one core · memory {human(d['mem_bytes'])}"
                          + (f" · {d['note']}" if d["note"] else ""))
                    for p in d["processes"]:
                        print(f"  {p.get('pid', ''):>7}  {p.get('cpu', 0):5.1f} %  {human(p.get('rss', 0)):>9}  "
                              f"{str(p.get('cmd', ''))[:90]}")
            case "build":
                started = time.monotonic()
                be.build(out, profile=a.profile, no_cache=a.no_cache)
                from .manage import remember_build
                remember_build(settings.get(inst.name), "Build", time.monotonic() - started)
            case "lock":
                be.lock(out, a.args or None, repo=bool(a.args))
            case "update":
                started = time.monotonic()
                be.update(out)
                from .manage import remember_build
                remember_build(settings.get(inst.name), "Update", time.monotonic() - started)
            case "export":
                from pathlib import Path
                from .recipe import export_recipe
                path = export_recipe(inst, Path(a.args[0]) if a.args else Path.home(), a.label)
                say(f"Exported the env of '{inst.name}' to {path}")
            case "rename" | "duplicate":
                from . import manage
                if not a.args:
                    raise GdlError(f"Usage: gdl -w NAME {a.command} NEW")
                if a.command == "rename":
                    manage.rename(settings, inst.name, a.args[0], out)
                elif manage.duplicate(settings, inst.name, a.args[0]):
                    say(f"'{a.args[0]}' is a copy of '{inst.name}'. Build it: pixi run gdl -w {a.args[0]} build")
                else:
                    say(f"'{a.args[0]}' is a copy of '{inst.name}'.")
            case "snapshot":
                from . import snapshots
                snap = snapshots.take(settings, inst, a.label)
                say(f"Snapshot {snap.id} of '{inst.name}' taken.")
            case "history":
                for e in journal.entries(inst):
                    mark = "  [undo: gdl undo " + e["id"] + "]" if journal.can_undo(inst, e) else ""
                    ref = f"  [snapshot {e['ref']}]" if e.get("ref") else ""
                    print(f"{e['when'].replace('T', ' ')[:16]}  {e['title']}{mark}{ref}")
                    for line in ([e["note"]] if e.get("note") else []) + e["details"]:
                        print(f"    {line}")
            case "undo":
                if not a.args:
                    raise GdlError("Usage: gdl undo ID   (ids: gdl history)")
                journal.undo(settings, inst, a.args[0], out, build=not a.no_build)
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


def self_update_cmd(settings: Settings, only_check: bool) -> int:
    from . import selfupdate
    c = selfupdate.check()
    selfupdate.remember_check(c)
    say(c.summary(), "31" if c.reason else "32")
    for line in c.log[:30]:
        print(f"  {line}")
    if len(c.log) > 30:
        print(f"  … and {len(c.log) - 30} more")
    if c.news:
        print("\n" + c.news + "\n")
    if only_check or not c.can_update:
        return 1 if c.reason else 0
    done = selfupdate.apply(settings, print)
    say("geodatalab updated." + (" Restart the manager (pixi run gdl) to use it." if done.restart else ""))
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
    inst = import_recipe(settings, r, name, a.workspace or str(Path.home() / "geodatalab-work"), paths)
    say(f"Created '{name}' from the recipe ({r.summary()}).")
    from .recipe import profile_note
    if note := profile_note(r.settings.get("profile", "")):
        say(note, "33")
    for d in r.data:
        if d["name"] not in paths:
            say(f"Data folder '{d['name']}' skipped (no --data {d['name']}=PATH); add it later in the Data tab.", "33")
    say(f"Build it: pixi run gdl -w {name} build", "34")
    return 0


if __name__ == "__main__":
    sys.exit(main())
