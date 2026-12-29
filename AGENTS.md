# geodatalab for coding agents and scripts

How to drive geodatalab from a coding agent (Claude Code, Cursor, …) or a script: find the right workbench, run analysis in it, read the result as data. People use the TUI (`pixi run gdl`). You use the CLI below.

All commands run from the geodatalab checkout as `pixi run gdl <command>`, or from any folder as `gdl <command>` when geodatalab was installed with its installer (the command is `~/.local/bin/gdl`). Add `-w NAME` to pick a workbench (or set `GDL_WORKBENCH`). Without it, gdl picks `default`, or the only workbench there is.

## Rules

1. **Look before you run.** `gdl list --json`, then `gdl info --json -w NAME`, to see what each workbench has (packages, data folders, services) before choosing one.
2. **Data folders are input.** Never write into a data folder, even when it isn't marked read-only. Containers enforce read-only. pixi can't, and `exec --json` warns you then. Write results to the workspace.
3. **Never delete the workspace,** a data folder, or a workbench. Destructive commands aren't part of this interface. Leave them to the user.
4. **Don't change the environment unasked.** Build, Lock, Update and Packages change what's installed. History records them and they can be undone (`gdl history`, `gdl undo ID`), but ask the user first.
5. **Always give long jobs a time limit** with `--timeout`, so a stuck script can't hang you.

## Read state

| Command | Gives |
|---|---|
| `gdl list --json` | Every workbench: `[{name, kind, backend, profile, template, frontend, state, port, url, workspace}]` |
| `gdl status --json -w NAME` | The same object for one workbench |
| `gdl url --json -w NAME` | `{url, running}`; `url` is `null` when nothing listens |
| `gdl info --json -w NAME` | The status object plus `packages {bundles, extras, apps}`, `data [{name, path, ro, ro_enforced}]`, `services {GDL_SERVICE_<NAME>: url}`, `grass_from` (QGIS workbenches), `last_build {when, what, seconds}`, `last_change {when, title}`, `update` |
| `gdl monitor --json -w NAME` | `{running, cpu_pct, cores, cpu_limit, mem_bytes, mem_limit, processes, notebooks, note}`. `cpu_pct` is a percentage of one core (200 = two cores busy) |
| `gdl history -w NAME` | Plain text: every change (packages with versions, settings, data folders, snapshots), newest first |

`state` is the word the TUI shows:
- `running`, `healthy` or `starting`: a front end or service is up.
- `stopped`.
- `ready` or `not built`: a pixi workbench without a front end. Use `exec`; there's nothing to start.
- `open` or `closed`: a GUI app workbench (QGIS, GRASS).
- `app open`: a workbench whose GUI app is open.

`kind` is `workbench` or `service`. For a service, `profile` and `frontend` are `null` and `template` names it (e.g. `postgis`).

## Run code

```bash
pixi run gdl -w forestry exec --json --timeout 600 -- \
  bash -c 'python scripts/chm.py "$GDL_DATA_LIDAR/tile.laz" results/chm.tif'
```

The command runs like the workbench's own shell:
- **Working folder:** the workspace (relative paths like `scripts/chm.py` start there).
- **Data folders:** use the variables, never a relative path: `$GDL_DATA_<NAME>` (name in capitals, dashes as `_`: `lidar-2024` → `GDL_DATA_LIDAR_2024`), or `$GDL_DATA/<name>`.
- **Variables:** `GDL_WORKSPACE`, `GDL_DATA`, `GDL_DATA_<NAME>`, `GDL_WORKBENCH`, and `GDL_SERVICE_<NAME>` (database URLs) are set.
- **stdin** is passed through: `exec --json -- python - < script.py`.

With `--json` you get one object on stdout:

```json
{"exit_code": 0, "stdout": "...", "stderr": "...", "seconds": 12.3,
 "timed_out": false, "truncated": false, "warnings": []}
```

- **Exit code:** gdl exits with the command's own code too.
- **`--timeout S`** stops the command and everything it started after S seconds: `exit_code` 124, `timed_out` true. In a container this uses `timeout` inside the container.
- **`truncated`:** stdout and stderr are kept up to 1 MB each; `truncated` is true when more was cut. Write big output to a file in the workspace instead.
- **Without `--json`,** output streams as usual (`--timeout` still works).
- **When exec refuses:**
  - A pixi workbench that isn't built: ask the user to Build it.
  - A container that isn't running: `gdl -w NAME start` first.

## Errors and exit codes

| Exit | Meaning |
|---|---|
| 0 | OK |
| 1 | gdl refused or failed. With `--json`, stdout is `{"error": "message"}` and the message is on stderr too |
| 2 | Wrong usage (e.g. `--json` on a command that doesn't have it) |
| 124 | `exec --timeout` stopped the command |
| other | `exec`: the command's own exit code |

`--json` exists on `list`, `status`, `url`, `info`, `monitor` and `exec`. Other commands print plain text for people, and their output may change between versions. Don't parse it.
