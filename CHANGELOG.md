# Changelog

All notable changes to geodatalab. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); dates are when the change was made.


## v0.6.1 "Strange Brew"

### Fixed
- **QGIS LTR gets new patches as soon as conda-forge publishes them** (3.44.17 now): it comes from conda-forge's LTR channel. Existing QGIS LTR workbenches: Lock (**l**), then Build (**b**).

## v0.6 "Strange Brew"

### Added
- **Uninstall:** the installer with `--uninstall` (Windows: `$env:GDL_UNINSTALL=1`; tried on Linux only so far) removes geodatalab, every workbench with its environment, image and database volume, the `gdl` command, the app and the PATH line. It asks first, and stops if files of yours are inside geodatalab's folder. The wizard now suggests `~/geodatalab-work` as the workspace, apart from the program in `~/geodatalab`.
- **One-line install for everyone:** `curl -fsSL …/install.sh | sh` (Linux, macOS) or `irm …/install.ps1 | iex` (Windows); tried on Linux only so far. No administrator rights, no other prerequisite: it installs pixi if needed (and git through pixi when the system has none), puts geodatalab in `~/geodatalab`, handles a drive that can't run programs, and adds a **GeoDataLab** app (app menu, Applications, Start menu) and a `gdl` command that works from any folder. Running it again updates. The docs' Get started is written for people new to the terminal.
- **Documentation in `docs/`:** a guide to every tab and option with screenshots, ten use cases from start to finish (trying a package, parking a project, PostGIS, QGIS + GRASS, working with a coding agent, running it on a remote machine over ssh with VSCodium; then real data: every building in a city from Microsoft's footprints, lidar to a CHM, road networks from OSM, STAC imagery), the command line and the agent guide. It is plain Markdown, readable on GitHub, and a website with [docsify](https://docsify.js.org) (no build step: `python -m http.server -d docs`). The README now lists the use cases. `tools/shots.py` remakes the screenshots.
- **`gdl exec -- COMMAND`:** run your own scripts and tools inside a workbench from a normal terminal, the same on both backends. It starts in the workspace with every `GDL_*` variable set, like the shell (data folders: `$GDL_DATA_<NAME>`). Input is passed through (`exec -- bash -s < clip.sh`) and the exit code is the command's, so scripts, cron and CI can rely on it. A container workbench must be running; a service runs it in its own container (`exec -- psql …`).
- **Stop workbenches when gdl quits:** Settings → *When gdl quits* → *Stop it*, per workbench (off by default: a long notebook keeps going). Quitting while others still run asks once: leave them running, stop them all, or cancel. When the terminal just closes, only the ones set to stop are stopped. GUI apps are never closed.
- **For scripts and coding agents: `--json`** on `list`, `status`, `url`, `info`, `monitor` and `exec`. New commands: `gdl list` (every workbench and its state, as the TUI shows it), `gdl info` (packages, data folders and whether read-only is enforced, services, last build and change), `gdl monitor` (CPU, memory, processes now). `gdl exec --json` returns `{exit_code, stdout, stderr, seconds, timed_out, truncated, warnings}`; `--timeout S` stops the command and everything it started (exit 124, also without `--json`). With `--json` an error is `{"error": …}` on stdout. [AGENTS.md](AGENTS.md) documents the shapes and the rules for agents. Plain output of the existing commands is unchanged; builds and updates from the CLI now also fill Overview's *Last build*.
- **History shows every change, and package changes can be undone.** The History tab (and `gdl history`) lists everything that changed in a workbench, newest first: packages after each Build, Lock, Update, Packages change or Restore, with the versions that moved (`~ qgis 4.4.0 → 4.4.1`); settings (data folders, read-only, profile, front end, workspace, port, limits, rename); snapshots. **Undo…** (`gdl undo ID`) puts the environment back as it was before a package change, and is recorded itself, so you can redo it. pixi keeps the last 20 undo points (text), containers the last 2 (old images). Passwords are never written; workspace and data contents never are either. `gdl history` now prints this timeline instead of only snapshot ids, and a new workbench's `.gdl/<name>/` folder exists from the start (its history begins there).
- **GRASS tools in QGIS from another workbench:** QGIS (latest) and GRASS can't share one environment, so a QGIS workbench can now borrow a GRASS workbench's GRASS: Settings → *GRASS tools in QGIS*. The Processing toolbox gets every GRASS algorithm, each run in the GRASS workbench's own environment (no library clash); Overview shows where it comes from. Renaming the GRASS workbench keeps the link, deleting it clears it. Linux and macOS.
- **`tools/audit_packages.py`:** a report on every package in `profiles.toml` (locked vs newest version, release dates, platforms, stale/behind/pin/gap flags) from conda-forge, PyPI and CRAN. Changes nothing; run it before a release.
- **Update geodatalab from the manager:** GDL Tools → *Check for updates* (gdl asks at start every 15 days whether to check, and fetches nothing unasked; GDL Settings → *Updates* turns that off) and *Update…*: a fast-forward `git` update that refuses clearly when files here were changed, the history has diverged, or it isn't a git clone. It reinstalls the manager's own env when that changed, says which workbenches need a Build (containers whose image recipe changed) or a Lock (pixi workbenches whose profile changed; Overview keeps reminding you), prints the one command that goes back, and restarts gdl. CLI: `gdl self-update [--check]`.

### Changed
- **Short README:** what geodatalab is, how to install it, a first workbench, the use cases and the profiles at a glance. The details live in `docs/`.
- **One name: workbench.** What used to be an *instance* is a **workbench** everywhere: in the manager, the docs, the settings file (`[workbench.<name>]`), the command line (`-w NAME`, `GDL_WORKBENCH`) and inside a workbench (`GDL_WORKBENCH`). Old settings files, `-i NAME` and `GDL_INSTANCE` keep working; the file is rewritten the new way at the next save.
- A pixi workbench with no front end and no GUI app shows **ready** (or **not built**) instead of a red "stopped", and offers no Start/Stop: there's nothing of its own to run. **s** says to use the shell (**h**) or `gdl exec`.
- **forestry image: detectree 0.9** (was 0.4.2 from 2022: its newer releases want lazrs < 0.9, so the image lock quietly kept an old one; lazrs is 0.8.2 there now, as laspy asks). Its OpenCV needs libgl1/libsm6/libxext6, now listed in the bundle. pixi already had 0.9.
- **All locks refreshed (2026-12-24):** every pixi env (all three platforms) and every image lock at today's versions: gdal 3.13, GRASS 8.6, HDF5 2.x, jupyter-collaboration 5 in the images. Every pixi profile builds and passes smoke on linux-64; the lab and forestry images too.
- **SAGA on pixi, ready to switch on:** the smoke check works with SAGA 9.14 (conda) as well as 9.8 (Debian), and the `saga` bundle's conda line is written and tested (lab on pixi with GRASS + SAGA in one env passes smoke against a local build of the conda-forge recipe). It turns on once conda-forge publishes SAGA.
- **QGIS (latest) comes with Qt WebEngine** (`pyqt6-webengine`): some plugins need its web views, and QGIS 4 doesn't pull it in. Existing QGIS workbenches get it with Lock (**l**).
- The smoke check now covers R (loads IRkernel), Julia (`julia --version`, and IJulia loads), netCDF4/h5py (write + read through HDF5) and LAZ (laspy + lazrs) in every profile that has them. Descriptions: lab and institute list everything they add; teaching is "Classroom" (it was called light, at ~2 GB).

### Fixed
- The README said `exec` finds data folders at `data/<name>`; that path doesn't exist from the workspace. It now says to use `$GDL_DATA_<NAME>` / `$GDL_DATA/<name>`.
- **The Julia kernel was missing on pixi** (institute, r+julia): installing IJulia failed at every build and only said so in one line. conda-forge's Julia expects a `conda` program that pixi doesn't have; the install now works without it, and the kernel goes into the workbench's own environment instead of your user folder. Existing workbenches get it with a Build.
- **Monitor showed nothing for scripts on a pixi workbench:** it only watched Jupyter's own processes, so scripts started from the shell (**h**) or with `gdl exec` were missed, and a workbench with no front end always said "Not running". It now follows every process started from the workbench (front end, shells, `gdl exec`, GUI apps, and what those start).
- A container workbench without a front end took 10 s to stop and was then killed: its `sleep` (PID 1) ignored the stop signal. It now stops at once (needs a Build).
- Two container workbenches without a front end couldn't run at the same time (both took port 8888, which nothing used): such workbenches now get a random local port.
- **GRASS GIS (pixi) relied on your system's GTK:** pixi doesn't run the setup scripts conda packages ship, so the env had no image-loader cache, settings schemas or icon cache. With your system's GTK hiding that, nothing showed; without it, SVG icons were missing and file dialogs could crash. Build and Lock now make these caches, and opening an app makes them once for envs built before.
- **Lock didn't move to the latest versions** when it should: locking every profile ran `pixi lock`, which keeps the versions a lock already has (now `pixi update`), and the image lock let uv keep the old file's versions (now `--upgrade`).

## v0.5 "Altered States"

### Added
- **PostGIS: version and database folder.** The wizard offers the version (PostgreSQL 15–19 with PostGIS 3.7; any other tag in Settings → Image) and an optional database folder of yours instead of a container volume. The folder outlives the instance: a new instance pointed at it gets the database back with its credentials (`geodatalab-service.toml` next to `data/`). The wizard says what a folder holds and picks the version that opens it; a start with a PostgreSQL major that can't open the data is refused with what to do. PostgreSQL 18+ images get their new data path (`/var/lib/postgresql`); existing instances keep theirs. Deleting the instance never touches the folder.
- **Snapshots:** a **History** tab keeps an instance's environment on request, shows what going back would change, and restores or deletes. CLI: `gdl snapshot [--label TEXT]`, `gdl history`, `gdl restore ID [--no-build]`. On the container backend a snapshot is the current image under its own tag; Restore switches the instance to it.
- **Quality of life:** *+ New* next to the instance list (moved from Overview); **?** help with every key and tab; **/** filters the instances, **↕** orders them by name, state or kind (remembered); a copy icon (▣) after each Overview value; **Rename…** (**F2**) and **Duplicate…** for workbenches (CLI `gdl rename NEW`, `gdl duplicate NEW`); Remove in Packages can be undone until Apply, new rows say `new`; Overview shows the last build and how long it took, the progress bar how long it took last time; a notice when a job ends on another tab and a desktop notification after one of over a minute (GDL Settings → Notifications, `notify-send` / macOS); the wizard's details pane scrolls.
- **Search conda-forge** from Settings → Packages (*Search…*) or `gdl search TERM`: part of a name or a pattern, best matches first, newest version shown.
- Bundles can **need** other bundles (`needs` in profiles.toml: `lidr`/`rpy2` → `r`, `duckdb` → `db`): the picker ticks them along and unticks dependents, Apply adds them, and the generator refuses a profile that lacks one.
- **Extra packages as a list** (Settings → Packages): one row per package with its version constraint, source and locked version, instead of one text line.

### Changed
- **Every instance has its own lock.** A pixi workbench's first Build copies its profile's part of `pixi.lock` (same versions, no solve) into `.gdl/<name>/env/`; Lock (**l**) and Update (**u**) then re-solve only that instance, with its package list taken from today's profiles.toml. Build installs the lock as it is and only says when profiles.toml has moved on (it used to re-solve own envs on its own). *Back to the profile* gives a fresh copy instead of the shared env. Container builds also tag the image `geodatalab:i-<name>`, so another build of the profile doesn't change it; Rename and Duplicate carry the tag along. `gdl lock` = this instance; `gdl lock PROFILE…` = the checkout's `pixi.lock` (where new instances start). Existing instances switch at their next Build; the old shared envs then show up in Free disk space.
- Recipes and snapshots whose profile this geodatalab doesn't have any more are accepted (pixi): the env is built from the lock, the front ends come from what it installs, and a note says CRAN packages / DuckDB extensions aren't added again. Container recipes still need the profile.

### Fixed
- `gdl import` with several instances and none called `default` asked to pick one with `-i` (import needs none).
- An extra package with a two-part constraint (`pyproj>=3,<4`) was split at the comma.

## v0.4 "Buckaroo Banzai"

### Added
- **New wizard** (60 % of the terminal, at least its old size): "What do you want?" first — forestry, remote sensing, data, climate, networks, cartography, teaching, minimal, the classic profiles, services and recipes in one list, with a panel showing what each contains and where it can run. Then how it runs (pixi or container, front end, workspace) and a suggested name; *Build it now* starts the build at once.
- Scripting commands without `-i` use the only instance when there is no `default`.
- **Front ends:** each workbench picks how you work with it: **JupyterLab**, **marimo** (reactive notebooks saved as `.py`) or **none** (shell only). Replaces `mode`; old settings are converted (`lab` → JupyterLab, `idle` → none). marimo comes with every profile that has JupyterLab.
- **minimal** profile: just Python + pip, no front end.
- **forestry** profile: lidar (laspy, LAZ, PDAL), forest structure (pyforestscan, detectree), terrain and hydrology (pysheds, xarray-spatial, pytopocomplexity, dsm2dtm), satellite imagery (pystac-client, odc-stac, spyndex), whitebox, and R with lidR, lasR, terra, RStoolbox, ForestTools, rGEDI and rgeomorphon (with an R kernel in Jupyter). pixi on Linux for now; the container image follows.
- Six more profiles: **remote-sensing** (STAC, spectral indices, Earth Engine), **data** (DuckDB, polars, pyarrow, dask-geopandas, terminal tools visidata and viewinline), **climate** (netCDF, GRIB, zarr, cf-xarray, MetPy, Cartopy), **urban** (OpenStreetMap, osmnx, networkx, pandana, PySAL), **cartography** (leafmap, lonboard, basemaps) and **teaching** (light: JupyterLab + Python GIS + maps). On pixi for every platform; container images not built yet.
- **Packages** (Settings, pixi workbenches): tick or untick the bundles of a workbench and add any conda-forge or PyPI package. Apply gives the instance its own environment (locked for this machine, current versions kept, a failed solve changes nothing) and rebuilds it; *Back to the profile* returns to the shared one. The front end choice follows the bundles. CLI: `gdl packages [--bundles=+a,-b] [--extras=SPECS] [--reset] [--no-build]`.
- **GUI apps (pixi env only):** QGIS (latest), QGIS LTR (the 3.44 line from main conda-forge: the `qgis_ltr` label is too slow to download) and GRASS GIS with its GUI, as a new wizard section and as bundles you can tick into any pixi workbench (Packages). Each gets its own environment (never in the shared `pixi.lock`). Start (or **a** / *Open app*) opens the app next to any front end, with the workspace, data folders and `GDL_SERVICE_*`; Overview shows the installed version, *Check for updates* asks the channels, Update (**u**) installs the newest release of its line; switch LTR ↔ latest by changing the profile. Settings → *App settings*: your normal QGIS/GRASS settings and plugins (default) or own ones per instance. A GUI app instance has nothing to start: *Open* installs it the first time and opens it; Overview hides Start/Stop/URL and shows open/closed. **Add to / Remove from app menu** (Linux): an XDG `.desktop` entry with the app's icon that runs `gdl -i <name> app`; CLI `gdl app [LABEL]`, `gdl menu [--remove]`. QGIS LTR (Qt 5) runs through XWayland (`linux_env`). GUI apps on Linux get the system's `libdrm` preloaded, `OCL_ICD_VENDORS` and `RUSTICL_ENABLE` (from the GPU's kernel driver): the env's old libdrm kept Mesa from loading, so GLX failed and OpenCL found no device. QGIS + GRASS in one env only solve with LTR (QGIS drops to 3.40).
- **Build progress:** a bar at the top of GDL Activity while building: pixi envs count installed packages against the lock (`312/740 packages`), container builds follow `STEP n/m`, solving shows a moving bar. The CLI prints a line every 10 %.
- Bundles can list R packages from CRAN (`cran`), installed after the pixi build when conda-forge doesn't have them.

### Changed
- Profiles are now built from **bundles** in one file, `requirements/profiles.toml` (pip, conda-forge and system packages plus smoke checks per bundle). `pixi.toml` and the per-profile pip lists are generated from it; the Dockerfile, smoke test and manager ask bundles instead of profile names. Same four profiles, identical environments (existing locks stay valid).
- Only instances that listen have a port: services and workbenches with a front end. GUI apps and shell-only workbenches have none (not shown, not reserved, not stored); picking JupyterLab or marimo later assigns a free one.
- Settings greys out the image tag and container limits for pixi workbenches (they only apply to containers).
- Container workbenches publish Jupyter on `127.0.0.1` only, like pixi workbenches and services. Set `GDL_BIND=0.0.0.0` to reach one from the network (token-protected); remote use over `ssh -L` works unchanged.

### Fixed
- The *Open* button for GUI apps did nothing (its handler was shadowed by another method of the same name; a test now catches any method defined twice). Open now answers at once, stays on Overview and returns in about a second; a crash in the app's first ~20 s is reported as a notification.
- Start (or Open app) right after *Build it now* ran against a half-installed pixi env and hung (seen with QGIS LTR). The TUI now runs one operation at a time, and a pixi build leaves a `building` marker that Start/Open app refuse on (CLI too).
- Start/Open app/Shell on a half-installed pixi env quietly installed the rest (`pixi run --frozen`); the manager now runs with `--as-is` and never installs behind your back.
- Build of an own env whose bundles changed in profiles.toml kept the old manifest; it now solves again (versions kept where they fit).
- A recipe exported from the shared env of a profile with platform-only packages (`data`: chafa, duckdb-cli) left them out of its manifest.

## v0.3 "After Hours"

### Added
- **GDL Settings** tab (far right, next to GDL Tools and GDL Activity): settings for the manager itself, for every instance.
  - **pixi environments**: in the checkout (`.pixi/envs`), pixi's cache folder, or a folder of your choice. Stored as pixi's own `detached-environments` in `.pixi/config.toml`, so a checkout on a `noexec` drive works: run `pixi config set --local detached-environments true` before the first `pixi run`. Refused while a pixi workbench runs or for a target on a `noexec` drive; instances with their own env (imported recipes) move too. The old environments show up in **Free disk space**.
  - **Container runtime**: auto, Podman or Docker (`GDL_RUNTIME` still overrides it for one run).
  - **Theme**.
  - Saved in a new `[gdl]` table in `geodatalab.toml`, which is never treated as an instance.
- **Monitor**, rebuilt:
  - CPU and memory as dot-matrix (braille) graphs side by side, for the instance only: its pixi env's processes (Jupyter, kernels and whatever they start) or everything in its container.
  - CPU in cores, scaled to the container's CPU limit or else all cores; smoothed so short blips stay small. Memory scaled to the container's memory limit or else the machine's RAM. A running instance always shows a one-dot floor.
  - **Notebooks** panel: state, CPU, memory, processes and threads of each kernel *including the processes it started* (multiprocessing, joblib). New state **background**: Jupyter reports idle while the notebook's threads or processes are still working.
  - Foldable **Processes** panel with thread counts, and foldable **Log** panel (the workbench log, live while open; **f** opens it).
- **Settings** has foldable **Container limits** (open when a limit is set) and **Data folders** panels.
- Start and Restart refuse while Settings has unsaved changes, and name the fields to save.
- After switching an instance's backend, Save says to build the new backend's env or image first.
- `CHANGELOG.md`.

### Changed
- Tabs: **Overview · Monitor · Settings** per instance, **GDL Tools · GDL Activity · GDL Settings** for the manager. The **Logs** tab moved into Monitor, the **Data** tab into Settings.
- pixi environment paths are asked from pixi (`pixi info --json`) instead of assumed under `.pixi/envs`.
- Container start only uses an image built for the instance's profile; the `geodatalab:latest` fallback applies only when it matches.
- Monitor CPU is measured from CPU-time deltas, including children that exited during the interval and processes started during it; containers use the container's own cgroup counter.

### Fixed
- Monitor showed a notebook as idle while background threads kept the CPU busy, and counted only the kernel process, not the workers it started.
- Monitor missed short-lived processes, and two monitors watching one container counted each other's sampling as load.
- A stopped instance kept showing its old CPU and memory history.
- PostGIS reported ready while the image's first-boot initialisation was still running; the health check now waits for the real server (`pg_isready -h 127.0.0.1`).
- `clean` crashed with a traceback when run without a terminal; it now does nothing and says why.
- The cleaner left pixi's empty wrapper folder behind after removing detached environments.

## Before this changelog

Up to `2c5c64c` (2026-11-25), in short:
- The bash manager (`geodatalab.sh` + `lib/*.sh`) replaced by `gdl/`, a Python package with a Textual TUI running in pixi's default environment; settings moved from `.geodatalab` to `geodatalab.toml` (converted automatically).
- Two interchangeable backends, container (Podman/Docker) and pixi; several instances per checkout; backend-independent workspace and data folders.
- Service instances from templates (PostGIS), on a shared network with `GDL_SERVICE_*` URLs.
- Free disk space, instance deletion with or without its files, recipes (export/import an instance's environment as one TOML file).
- `pixi.lock` for linux-64, osx-arm64 and win-64; GitHub Actions removed (tests run locally with `pixi run test`).
