<p align="center">
  <img src="images/logo_nobg.png" width="350" alt="geodatalab">
</p>

<h1 align="center">geodatalab</h1>

<p align="center">
  A geospatial workbench on Linux, macOS or Windows: in a container (Podman/Docker) or a pixi environment
</p>

---

A GIS workstation you don't have to set up by hand every time. Python GIS, [GRASS](https://grass.osgeo.org), [R](https://www.r-project.org), lidar tools, databases, the usual suspects, served through [JupyterLab](https://jupyter.org), [marimo](https://marimo.io), [QGIS](https://qgis.org) or a plain shell. A small terminal app (the **manager**) creates and runs them. You can have several of these **instances** going at once, each with its own packages, folders and port, and they don't step on each other's toes.

It runs either in a container ([Podman](https://podman.io) or [Docker](https://www.docker.com)) or in a [pixi](https://pixi.sh) environment, which needs neither a container runtime nor root. Your workspace and data folders show up in the same place on both, so a notebook doesn't care which one it's on.

Every instance has its own lock with the exact version of every package, so updating one never drags the others along, and a project you park for six months still builds the same when you come back. Or if you are about to break something, just take a snapshot first.

## Contents

[About](#about) · [Quick start](#quick-start) · [The manager](#the-manager) · [Profiles](#profiles) · [Your own packages](#your-own-packages-pixi) · [Reproducibility](#reproducibility) · [GUI apps](#gui-apps-qgis-and-grass-gis) · [Services](#services-postgis-and-friends) · [Folders](#workspace-and-data-folders) · [Backends](#backends) · [Terminal tools](#terminal-tools) · [Scripting](#scripting) · [Settings](#settings) · [Development](#development) · [To do](#to-do) · [Credits](#credits)

## About

This grew out of several projects, cause I was tired of setting up every machine again and juggling what each project needed. I also wanted to come back to a hibernating project after several months and find it still working, not broken by newer packages, and also cause I'm sort of an "Evel Knievel" distro hopper, so my setup has to survive the next jump.

The project was already somehow working, but scattered and held together with a lot of tape. Now, with the "advent" of AI, it come to fruition, and it's somewhat ready for the public.

## Quick start

All you need is [pixi](https://pixi.sh). Podman or Docker only if you want the container backend.

```bash
# Linux / macOS
curl -fsSL https://pixi.sh/install.sh | sh
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm -useb https://pixi.sh/install.ps1 | iex"

git clone https://github.com/ulmi/geodatalab.git
cd geodatalab
pixi run gdl          # opens the manager
```

> Cloned it onto a drive mounted `noexec` (some data disks are)? Programs can't run from there, and pixi keeps its environments inside the checkout. Send them to pixi's cache folder before the first run with `pixi config set --local detached-environments true`. You can change your mind later in GDL Settings.

The manager starts empty. Press **n** (or click **+ New**) and the wizard asks:

1. What do you want? A profile to work with data, a GUI app like QGIS, a service like PostGIS, or an environment someone sent you as a recipe file. The panel on the right tells you what's in it, where it runs and roughly how much disk it eats.
2. How should it run? pixi or a container, JupyterLab, marimo or nothing, and where your workspace is. If something can't work on your machine, it says so instead of failing later.
3. A name. It suggests one. *Build it now* is ticked, so it gets going straight away. When it's done, **s** starts it.

![Creating a forestry workbench: pick what you want, how it runs, a name](images/new-instance.gif)

## The manager

![The manager: instances on the left, the selected one's Overview on the right](images/manager.png)

Instances on the left, the selected one on the right. Everything has a key, and **?** shows them all if you forget (I do).

| Tab | What's there |
|-----|--------------|
| **Overview** | State, URL, folders, versions, when it was last built. Click **▣** next to a value to copy it. Rename (**F2**), Duplicate and Export recipe live here too |
| **Monitor** | CPU and memory of this instance only. Its notebooks (idle, busy, or "idle" but secretly still crunching), their processes, the live log |
| **Settings** | Backend, profile, front end, port, workspace, container limits, **Packages** and **Data folders** |
| **History** | Snapshots of the environment, to go back to |
| **GDL Tools** | Free disk space (**k**): pixi cache, unused envs and images, leftovers. You pick what goes |
| **GDL Activity** | What the manager is up to (builds, locks, deletes), with a progress bar |
| **GDL Settings** | Where pixi puts environments, Podman or Docker, notifications, theme |

Above the list, **↕** sorts it and **/** filters it. If a long build finishes while you're off doing something else, you get a nudge, and a desktop notification if it took over a minute.

**d** deletes an instance and its files (its env or image, unless another instance uses it too). Tick *Keep these files on disk* if you only want it off the list. Your workspace and data are never touched, by delete or by the cleaner.

Quitting the manager doesn't stop Jupyter.

## Profiles

A profile is what goes in a workbench. They're made of bundles (GIS, maps, databases, R, …) and you can tweak them per instance, see [Your own packages](#your-own-packages-pixi).

| Profile | What's in it | Runs on |
|---------|--------------|---------|
| `minimal` | Python and pip. That's it. Add what you need and live in the shell | anywhere |
| `teaching` | JupyterLab, Python GIS, maps, leafmap. Small, installs fast on any laptop | anywhere |
| `kitchen` | Python GIS, scikit-learn, scikit-image, xarray-spatial, [PySAL](https://pysal.org) (libpysal, esda, mgwr, momepy), JupyterLab, [JupyterGIS](https://jupytergis.readthedocs.io), [DuckDB](https://duckdb.org), [whitebox](https://www.whiteboxgeo.com) | anywhere |
| `lab` | kitchen plus GRASS GIS, [SAGA GIS](https://saga-gis.sourceforge.io), netCDF4, h5py *(default)* | anywhere (SAGA: container only, for now) |
| `institute` | lab plus R, [Julia](https://julialang.org) and rpy2 | pixi: Linux · container: anywhere |
| `r+julia` | JupyterLab with R and Julia, no GIS | pixi: Linux · container: anywhere |
| `remote-sensing` | [STAC](https://stacspec.org) catalogues (pystac-client, odc-stac), spectral indices (spyndex), [Google Earth Engine](https://earthengine.google.com) (earthengine-api, [geemap](https://geemap.org)), ML, netCDF/HDF5 | anywhere |
| `data` | DuckDB (with its CLI and the spatial, pdal and raster extensions), [polars](https://pola.rs), pyarrow, pyogrio, dask-geopandas, [PostGIS](https://postgis.net), plus [visidata](https://www.visidata.org) and [viewinline](https://pypi.org/project/viewinline/) for the terminal | anywhere |
| `climate` | netCDF, GRIB (cfgrib), [zarr](https://zarr.dev), cf-xarray, [MetPy](https://unidata.github.io/MetPy), [Cartopy](https://scitools.org.uk/cartopy) | anywhere |
| `urban` | [OpenStreetMap](https://www.openstreetmap.org) ([osmnx](https://osmnx.readthedocs.io), quackosm, pyrosm), networkx, pandana, PySAL, momepy | anywhere |
| `cartography` | [leafmap](https://leafmap.org), [lonboard](https://developmentseed.org/lonboard), contextily basemaps, mapclassify | anywhere |
| `forestry` | Lidar (laspy, LAZ, [PDAL](https://pdal.io)), forest structure (pyforestscan, detectree), terrain and hydrology (pysheds, xarray-spatial, pytopocomplexity, dsm2dtm), satellite imagery, whitebox, DuckDB with point clouds, and R with **[lidR](https://github.com/r-lidar/lidR)**, **[lasR](https://github.com/r-lidar/lasR)**, terra, RStoolbox, ForestTools, rGEDI, rgeomorphon | pixi: Linux · container: anywhere |

"anywhere" means both backends on Linux x86-64, Apple Silicon Macs and Windows x64. Disk, for scale: `kitchen` is about 1.9 GB, `lab` 2.5 GB, `institute` 4.3 GB.

Front end, per instance in Settings: **JupyterLab** (default), **marimo** (reactive notebooks that are plain `.py` files, comes with every profile that has JupyterLab) or **none** if the shell (**h**) or VS Code is your thing.

## Your own packages (pixi)

**Settings → Packages** lists all the bundles, with the profile's ones ticked. Tick, untick, and add single packages under *Extra packages*: a name, a version if you care (`3.7` means any 3.7.x; `>=3,<4` and `==3.7.1` work too), and [conda-forge](https://conda-forge.org) or [PyPI](https://pypi.org). Can't remember the exact name? **Search…** looks it up on conda-forge, part of the name is enough.

Each package gets a row with the version it ended up with. **Remove** crosses one out, press it again and it's back. Nothing actually happens until **Apply…**. Then the instance's environment is solved again (locked for this machine, keeping the versions it already had) and rebuilt. Other instances on the same profile don't notice a thing. **Back to the profile…** undoes the whole adventure.

Some bundles drag in others (`lidr` and `rpy2` need `r`), and the picker ticks those for you. A nice way to start is `minimal` plus only what you need; tick `jupyter` or `marimo` if you want a front end. Container workbenches stick to their profile for now.

## Reproducibility

This is the whole point, really: set it up once, come back whenever, find it the way you left it.

### Locks

Every instance has its own **lock**: the exact version of every package, down to the file it was downloaded from and its checksum. A build installs what the lock says. Nothing newer, nothing older, no surprises.

- A new pixi instance starts from the repo's `pixi.lock`. Its first Build copies its profile's part into `.gdl/<name>/env/pixi.lock`, so it gets the same versions everyone starts with, without waiting for a solver.
- From then on that lock is the instance's alone. Update one instance and the others stay exactly where they were.
- Container instances work a bit differently: the lock is per profile (`requirements/locks/<profile>.lock`), but each instance keeps the image it was built with, tagged `geodatalab:i-<name>`, so building the profile again for someone else doesn't swap it under you.

Three keys decide when versions move:

| Key | What it does |
|-----|--------------|
| **b** Build | Installs exactly what the lock says. Safe: nothing changes |
| **l** Lock | Asks for the newest versions that fit and writes a new lock. Installs nothing yet |
| **u** Update | Lock, then Build, then a restart if it was running |

If geodatalab itself changed in the meantime (a newer version added a package or a pin to the profile), Build still sticks to your lock and just tells you. Lock or Update brings the change in when you want it.

### Snapshots: take one, go back

1. **History → Snapshot now**, with a note if you like ("before the QGIS update").
2. Later, highlight a snapshot to see what going back would add, remove or change.
3. **Restore…** puts exactly those versions back and rebuilds. Only that instance is affected.

A good habit: snapshot, then Update. Don't like the result? Restore, and you're back in a minute.

Snapshots happen only when you ask. They keep the environment, not your workspace or data, and not stuff you `pip install`ed by hand (it tells you which). On the container backend a snapshot is just another tag on the image, so it costs almost nothing. From a terminal: `gdl snapshot --label "…"`, `gdl history`, `gdl restore ID`.

### Recipes: another machine, or next year

**Export recipe…** (Overview, or **e**) writes the environment to one small text file, `~/<name>.gdlenv.toml`: settings plus the whole lock, no data and no paths from your machine. Keep it with the project. On another machine, or a year later: **n** → *From a recipe file*, say where the workspace and data folders are, and it builds the same thing.

It even works when that geodatalab no longer has the recipe's profile: the lock is the whole environment, only extras like CRAN packages aren't added again (it tells you). Two catches. If you changed the instance in Packages, its lock is for your kind of machine only, so a Linux recipe won't build on a Mac. And a container recipe only remembers the image tag: if that image is gone, it rebuilds from today's locks.

### What isn't locked

- The Debian packages inside the container image (GRASS, SAGA, system libraries) follow Debian trixie's updates.
- CRAN packages (`forestry`) and DuckDB extensions are whatever is current when you build.
- The base image isn't pinned to an exact digest (yet).
- Anything you `pip install` by hand.

So the pixi and Python side is exact, and the container's system layer can drift a little.

## GUI apps: QGIS and GRASS GIS

The wizard has a **GUI apps** section for **QGIS**, **QGIS LTR** and **GRASS GIS** (pixi only). These have nothing to start. **a** (or *Open* in Overview) installs the app the first time and opens it, with your workspace, data folders and database addresses set, same as a notebook gets.

Overview shows the version. *Check for updates* asks conda-forge, and **u** moves to the newest release of the same line, so LTR stays LTR. The apps use your usual QGIS/GRASS settings and plugins unless you give the instance its own (*App settings*). On Linux, *Add to app menu* puts it in your desktop menu, icon and all.

You can also tick `qgis`, `qgis-ltr` or `grass` into any pixi workbench and have the app next to JupyterLab. QGIS and GRASS only agree to share an environment with QGIS LTR, so for the newest of both, make two instances. Apple Silicon Macs don't have QGIS 4 on conda-forge yet (3.40 is the latest there).

## Services: PostGIS and friends

The manager also runs ready-made service containers from [`templates/`](templates/). **n**, pick one under *Run a service* (PostGIS, say), then the image (Debian or Alpine), the version ([PostgreSQL](https://www.postgresql.org) 15 to 19, PostGIS 3.7) and, if you like, a **database folder**. Then **s**.

![Step 2 of the wizard for PostGIS: image, version and a database folder](images/tui2.png)

Every workbench finds the service's address in `GDL_SERVICE_<NAME>`, already right for wherever it runs:

```python
import os
from sqlalchemy import create_engine
eng = create_engine(os.environ["GDL_SERVICE_GISDB"])
gdf.to_postgis("parcels", eng)            # psycopg2 + GeoAlchemy2 come with every GIS profile
```

**Database folder.** Leave it empty and the data lives in a container volume, gone when you delete the instance. Give it a folder of yours and the database sits there instead, outside the container: delete the instance, make a new one pointed at the same folder, and you're back, password and all. The wizard tells you what it finds in the folder, and if the database there is another PostgreSQL version it switches to the one that opens it. You don't have to reuse anything, though: an empty folder (or none) gives a fresh database. On Linux the files belong to the container's postgres user, so to remove the folder by hand use `podman unshare rm -rf <folder>` (Podman) or `sudo` (Docker).

**Versions.** Another PostGIS on the same PostgreSQL (3.6 → 3.7, say) is just a new image: change it in Settings → Image, restart, then run `SELECT postgis_extensions_upgrade();` in the shell (**h**). A new PostgreSQL major (17 → 18) can't open the old data; geodatalab refuses to start it rather than let it fail halfway. Make a new instance with the new version and another folder, then carry the data over with `pg_dumpall` and `psql`.

Containers find each other by name on the `geodatalab` network. Ports are published on `127.0.0.1`, so pixi workbenches and QGIS use `localhost:<port>`. The password is generated for you. **h** opens `psql`, **u** pulls a newer image, and your own templates go in `templates.d/`.

## Workspace and data folders

Same layout on every backend, so notebooks move between them untouched:

```
workspace/        your workspace (read-write)
data/<name>/      each data folder (read-only is enforced on the container backend)
```

```python
import os
from pathlib import Path
dem = Path(os.environ["GDL_DATA"]) / "ccdrn" / "dem.tif"   # or os.environ["GDL_DATA_CCDRN"]
```

Data folders are added in **Settings → Data folders**.

## Backends

| Backend | What runs | Good to know |
|---------|-----------|--------------|
| `pixi` | A conda-forge environment, Jupyter as a normal process | No container runtime, no root. Linux x86-64, Apple Silicon Macs, Windows x64. No SAGA yet (it's not on conda-forge) |
| `container` | A Podman or Docker image on Debian trixie | Everything, SAGA and lasR included. Linux, macOS, Windows |

On pixi, `institute`, `r+julia` and `forestry` are Linux only (conda-forge has no Julia for macOS or Windows, and R's lidR is Linux only), so use the container there. The wizard greys out what can't work and tells you why. You can switch an instance's backend in Settings while it's stopped, then Build.

Remote box? Clone it there, `ssh box 'cd geodatalab && pixi run start'`, then `ssh -L 8888:localhost:8888 box`.

[VS Code Dev Containers](https://code.visualstudio.com/docs/devcontainers/containers) work too: `.devcontainer/` uses the same compose files, so VS Code sees the same `/gdl/workspace` and `/gdl/data/<name>`. Build the image, then *Reopen in Container*.

## Terminal tools

For the shell (**h**, which already has the workspace, data folders and `GDL_SERVICE_*` set):

| Tool | What it does | Where |
|------|--------------|-------|
| [GDAL](https://gdal.org) (`gdalinfo`, `ogr2ogr`, …), [PDAL](https://pdal.io) | Poke at, convert and reproject rasters, vectors and point clouds | Every image; pixi profiles with GIS |
| [visidata](https://www.visidata.org) | Browse and filter tables (CSV, Parquet, SQLite, …) | `data` |
| [viewinline](https://pypi.org/project/viewinline/) | Draws rasters, vectors and tables right in the terminal, even over ssh | `data` |
| [`duckdb`](https://duckdb.org/docs/api/cli/overview) | SQL on files, with the [spatial](https://duckdb.org/docs/stable/core_extensions/spatial/overview), [pdal](https://github.com/ahuarte47/duckdb-pdal) and [raster](https://github.com/ahuarte47/duckdb-raster) extensions already installed, so they work offline | `data`, `forestry` (no CLI on Windows pixi) |

```sql
LOAD pdal; LOAD spatial;
SELECT count(*), avg(Z) FROM PDAL_Read('/gdl/data/lidar/tile.laz');
```

Want them in another pixi workbench, even `minimal`? Tick `cli` or `duckdb` in Packages.

## Scripting

Anything the manager does, the terminal can do. `-i NAME` picks the instance; leave it out and you get `default`, or the only one there is.

```bash
pixi run start | stop | restart | status | url | open | logs | shell
pixi run build [--profile lab] [--no-cache]     # build the env or image
pixi run lock                                   # this instance to the latest versions (only this one)
pixi run gdl -i pinhel update                   # re-lock, rebuild, restart

pixi run gdl -i pinhel packages --bundles=+db,-leafmap --extras="qgis pypi:viewinline"
pixi run gdl search geopand                     # find a conda-forge package
pixi run gdl -i pinhel snapshot --label "before update"
pixi run gdl -i pinhel history                  # list snapshots; restore ID goes back
pixi run gdl -i pinhel rename pinhel-old        # or: duplicate NEW
pixi run export ~/pinhel.gdlenv.toml
pixi run import ~/pinhel.gdlenv.toml --name pinhel --workspace ~/work --data ccdrn=/media/disk/CCDRN
pixi run gdl -i qgis app                        # open a GUI app; menu [--remove] for the app menu
```

`pixi.toml` comes from the same profiles as the image, so you can skip the manager altogether: `pixi run -e lab jupyter lab`.

## Settings

The manager writes `geodatalab.toml`, but it's yours to edit too (there's a [`geodatalab.example.toml`](geodatalab.example.toml); the real one isn't committed):

```toml
backend = "pixi"
profile = "lab"
port = 8888
workspace = "/home/me/projects"

[[data]]
name = "ccdrn"
path = "/media/disk1/CCDRN"
ro = true

[instance.pinhel]     # another workbench: only what's different
port = 8890
profile = "kitchen"

[gdl]                 # the manager itself (GDL Settings)
runtime = "podman"    # "" = whatever it finds
theme = "nord"
```

| Variable | Effect |
|----------|--------|
| `JUPYTER_TOKEN` | Fixed Jupyter token (unset = a random one) |
| `GDL_INSTANCE` | Same as `-i NAME` |
| `GDL_BACKEND` | Use another backend this once |
| `GDL_RUNTIME` | `podman` or `docker` this once |
| `GDL_BIND` | Listen address (default `127.0.0.1`; `0.0.0.0` opens it to the network, still behind the token) |
| `GDL_CONFIG` | Use another settings file |

## Development

[`requirements/profiles.toml`](requirements/profiles.toml) is where packages are decided; `pixi.toml` and the image's requirement files are generated from it. `pixi.lock` and `requirements/locks/` pin the exact versions new instances start from, so commit them. To move that starting point: `pixi run lock <profile> ...` (plain `pixi run lock` only re-locks the selected instance).

`pixi run test` runs the manager's tests. To check an environment, run `python tests/smoke.py` in its shell (in a container: `python /opt/geodatalab/smoke.py`).

The image is multi-stage. The SAGA and GRASS Python APIs come from Debian packages and are bridged into the venv without breaking PEP 668, and the build fails if they don't import.


## To do

- [ ] **Docs and a website:** a proper user guide (install, each profile, how-tos) and a project page with screenshots.
- [ ] **GUI apps, tried for real:** build and open QGIS, QGIS LTR and GRASS GIS, macOS and Windows.
- [ ] **SAGA on pixi:** a conda-forge recipe for SAGA GIS (planned). And pylasr on pixi.
- [ ] **Update geodatalab from the manager:** notice there's a new version, pull it, tell which instances need a rebuild.
- [ ] **Custom environments:** start empty, pick your own channels, set a command to run.
- [ ] **Packages on containers:** a per-instance image on top of the profile's image.
- [ ] **Packages picker:** tick single packages inside a bundle.
- [ ] **Images for the newer profiles** (remote-sensing, data, climate, urban, cartography, teaching), built when someone needs one.
- [ ] **Stacks:** services made of several containers, starting with [G3W-SUITE](https://g3wsuite.it) (PostGIS + QGIS Server + web client).
- [ ] **Agents in instances:** let coding agents (Claude Code, Codex, …) use an instance as their geospatial toolbox instead of downloading stuff into throwaway envs: `gdl exec -i NAME -- cmd`, `gdl info --json`, an `AGENTS.md` guide written into a project (`gdl agent`), and an "agent sandbox" in the wizard (container backend: it only sees the workspace and data). An MCP server only if an agent without a shell ever needs one.
- [ ] **Remote use:** `--host` to start a workbench over ssh and open the tunnel.
- [ ] **[Nix](https://nixos.org) backend.** maybe.
- [ ] **More platforms:** Linux ARM and Intel Macs on pixi; R and Julia profiles on macOS and Windows.

## Credits

geodatalab is mostly glue around other people's great work.

**Built on**

- [pixi](https://pixi.sh): installs and locks every environment, and runs the manager itself. The pixi backend is pretty much "let pixi do it".
- [Textual](https://textual.textualize.io) (and [Rich](https://github.com/Textualize/rich) underneath): the whole terminal UI, from the instance list to the dot-matrix graphs.
- [conda-forge](https://conda-forge.org): where nearly every package comes from.

**Ideas borrowed, with thanks, from**

- [lazydocker](https://github.com/jesseduffield/lazydocker) and [lazygit](https://github.com/jesseduffield/lazygit): one keyboard-driven screen for everything, a key per action in the footer
- [btop](https://github.com/aristocratos/btop): the Monitor tab's graphs
- [harlequin](https://github.com/tconbeer/harlequin): a Textual TUI that feels like an app
- [podman-tui](https://github.com/containers/podman-tui): a terminal UI for Podman, local or remote
- [dtop](https://github.com/StakeSquid/dtop): container stats, log filtering and inspection in Textual
- [LayerSmith](https://github.com/r0lfi/layersmith): reproducible, digest-pinned image builds and offline exports
- [OSGeo4W](https://trac.osgeo.org/osgeo4w/): picking GIS packages from a curated list

## License

[MIT](LICENSE)
