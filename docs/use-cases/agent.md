# Work with a coding agent

Let Claude Code, Codex, Cursor or Gemini CLI do the legwork of an analysis: find the workbench that has the right tools, write the script, run it next to your data, read the result, fix what broke, and tell you what it found. geodatalab gives the agent a small, safe interface: the agent reads state and runs code; you keep the decisions that change things.

**You'll use:** `--json` on `list`, `info`, `exec`, `monitor` · an `AGENTS.md` in your project · your agent's permissions.

## Why use a workbench instead of letting the agent install things

Left alone, an agent `pip install`s into whatever Python it finds, or makes a throwaway env every time. With geodatalab it works in **your** environment: GDAL, PDAL, GRASS and R already there, locked, the same one your notebooks use. Its results can be reproduced, because the environment is recorded.

## 1. Tell the agent where geodatalab is

Open the agent in your **project folder** (the workbench's workspace) and put a short `AGENTS.md` there, the instructions file coding agents read:

```markdown
# Tools

Run all code in the geodatalab workbench "forest", not on this machine's Python:

    gdl -w forest exec --json --timeout 900 -- <command>

It starts in this folder (the workspace). Input data is read-only in $GDL_DATA_LIDAR and $GDL_DATA_DEM.
Write results to results/. Check what's installed with `gdl -w forest info --json`.
Never change packages or settings; ask me. The full rules: ~/geodatalab/AGENTS.md
```

> [!NOTE]
> Open the agent in your project, not in the geodatalab checkout: that's geodatalab's source code, and the agent would take it for the project.

## 2. Let it run gdl without asking every time

Every agent can approve commands up front; only the name differs (permissions, an allow list, auto-approve). Give it the same three lists:

- **allow:** `exec`, `list`, `info`, `monitor`: they read, or run code in the workbench
- **ask:** `packages`, `update`: they change the environment
- **deny:** `clean`

In Claude Code, for example, that's the project's `.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(gdl -w forest exec:*)",
      "Bash(gdl list:*)",
      "Bash(gdl -w forest info:*)",
      "Bash(gdl -w forest monitor:*)"
    ],
    "ask": [
      "Bash(gdl -w forest packages:*)",
      "Bash(gdl -w forest update:*)"
    ],
    "deny": [
      "Bash(*gdl*clean*)"
    ]
  }
}
```

## 3. A session, step by step

You ask: *"Make a canopy height model for every tile in the lidar folder and tell me the mean canopy height per tile."* What the agent does, and what it sees:

**It looks before it runs.**

```bash
gdl -w forest info --json
```
```json
{"name": "forest", "backend": "pixi", "profile": "forestry", "state": "ready",
 "packages": {"bundles": ["base", "lidar", "forest", "terrain", "r", "lidr", "..."], "extras": [], "apps": {}},
 "data": [{"name": "lidar", "path": "/data/lidar", "ro": true, "ro_enforced": false}],
 "services": {}, "last_build": {"when": "2026-12-29T15:41", "what": "build", "seconds": 4}}
```

PDAL and lidR are there; the tiles are in `$GDL_DATA_LIDAR`; nothing needs installing.

**It writes a script into your workspace** (`chm.py`, which you can read and keep), then **runs it with a time limit:**

```bash
gdl -w forest exec --json --timeout 900 -- python chm.py
```
```json
{"exit_code": 0, "seconds": 212.4, "timed_out": false, "truncated": false,
 "stdout": "tile_001 18.7\ntile_002 21.2\n...", "stderr": "",
 "warnings": ["read-only data folders are not enforced on pixi: the command could write to them"]}
```

**When it fails, it reads `stderr` and tries again.** `exit_code` is the script's own; `124` means the time limit stopped it, along with everything it started.

**For a long job, it checks progress** instead of waiting blind:

```bash
gdl -w forest monitor --json      # {"running": true, "cpu_pct": 395.0, "mem_bytes": 6.1e9, "processes": [...]}
```

**Then it reports**, with the numbers, the files it wrote in `results/`, and (if you ask) the exact package versions from `info --json` for your methods section.

## What keeps your work safe

| Risk | What stops it |
|---|---|
| Overwriting input data | Data folders are read-only. Enforced on the **container** backend; on pixi the agent is told (`warnings`) and the rules forbid it |
| Deleting things | The command line has no delete; deleting a workbench is done in the manager. `clean` wants a typed `y` and stops without an answer; the `deny` rule above keeps the agent from piping one in |
| Breaking the environment | Rules say ask first. If it happens anyway, **History** shows what changed and **Undo** puts it back |
| A script that never ends | `--timeout` stops it and everything it started (exit 124) |
| Seeing your whole disk | On the **container** backend, `exec` sees only the workspace and data folders. On pixi it runs as you, on your machine |
| Huge output flooding the agent | `stdout`/`stderr` are cut at 1 MB (`truncated: true`) |

For code you don't fully trust, use a **container** workbench: read-only data and a filesystem limited to what you mounted.

## Things to ask

- *"Which of my workbenches can read LAZ files and has lidR? Use that one."*
- *"Clip the DEM to the parcels in gisdb, compute slope with GRASS, and give me the area above 30 % per parcel."*
- *"Load every GeoPackage in the data folder into PostGIS (gisdb) and list the tables with their row counts."*
- *"Run the NDVI notebook for June to August 2026 and plot the median."*
- *"The forest workbench seems slow. What's it doing?"*
- *"Write the methods paragraph: which versions of GDAL, PDAL and lidR did we use?"*

## On a server

The agent can stay on your laptop and run gdl on a remote machine through ssh; every JSON command works the same:

```bash
ssh box '~/.local/bin/gdl -w forest exec --json --timeout 900 -- python chm.py'
```

See [geodatalab on a remote machine](remote.md).

## Coming later

Creating workbenches and changing settings from the command line, `exec --offline` (no network for the run), agent actions marked as such in History, and an MCP server. The full interface: [Scripts and agents](../code/agents.md).
