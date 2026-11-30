<p align="center">
  <img src="images/logo_nobg.png" width="350" alt="geodatalab">
</p>

<h1 align="center">geodatalab</h1>

<p align="center">
  A geospatial workbench on Linux, macOS or Windows: in a container (Podman/Docker) or a pixi environment
</p>

---

A headless GIS workstation served through JupyterLab and [JupyterGIS](https://jupytergis.readthedocs.io). Use the browser, VS Code Dev Containers, or a shell. One manager drives every backend, with the same profiles and the same folder layout.

## About

This grew out of several projects, cause I was tired of setting up every machine again and juggling what each project needed. I also wanted to come back to a hibernating project after several months and find it still working, not broken by newer packages, and also cause I'm sort of an "Evel Knievel" distro hopper, so my setup has to survive the next jump. The project was already somehow working, but scattered and held together with a lot of tape. Now, with the "advent" of AI, it come to fruition, and it's somewhat ready for the public.

## Quick start

The only thing to install is [pixi](https://pixi.sh). Docker or Podman is needed only for the container backend.

```bash
# Linux / macOS
curl -fsSL https://pixi.sh/install.sh | sh
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm -useb https://pixi.sh/install.ps1 | iex"

git clone https://github.com/ulmi/geodatalab.git
cd geodatalab
pixi run gdl          # opens the manager
```

**Checkout on a drive that can't run programs** (mounted `noexec`, such as some data disks): pixi keeps its environments inside the checkout by default, so tell it to put them in its cache folder *before* the first run:

```bash
pixi config set --local detached-environments true   # only this checkout; or a folder instead of true
```

Change it later in **GDL Settings**.

The manager opens on an empty list. Press **n** (or **New instance…**) and the wizard asks three things:

1. **What do you want?** Work with data (forestry, remote sensing, data wrangling, climate, networks, cartography, teaching, or just Python), one of the classic profiles (kitchen, lab, institute, r+julia), a **service** such as PostGIS, or an environment from a recipe file. The panel beside the list shows what each one contains, where it can run and, next to its name, about how much disk it needs.
2. **How should it run?** pixi or a container (one that can't work on this machine says why), the front end (JupyterLab, marimo or none) and your workspace folder. For a service: the image.
3. **A name**, suggested from your choice. *Build it now* is ticked, so a workbench starts building right away; then press **s** to start.

The settings go to `geodatalab.toml`. Without `-i`, the scripting commands use the instance called `default`, or the only one if there is just one.

![Creating a forestry workbench: pick what you want, how it runs, a name](images/new-instance.gif)

## The manager

```
┌ Instances ───────────────┐┌ Overview │ Monitor │ Settings │      GDL … ┐
│ default  pixi       8888 ││ default   pixi · kitchen · jupyterlab · port 8888 │
│ pinhel   container  8890 ││ State:      healthy                             │
│                          ││ URL:        http://localhost:8888/lab?token=…   │
└──────────────────────────┘└─────────────────────────────────────────────────┘
 s Start  x Stop  r Restart  o Open  c Copy URL  h Shell  b Build  l Lock  u Update  f Logs  n New  d Delete  q Quit
```

- **Overview:** state, URL and folders of the selected instance.
- **Monitor:** what the selected instance uses — its pixi env's processes (Jupyter, kernels and whatever they start) or everything in its container, nothing else on the machine. CPU (in cores, of all cores) and memory as dot-matrix graphs; **Notebooks** with idle/busy/background, CPU, memory, processes and threads of each kernel *including the processes it started* (multiprocessing, joblib); foldable **Processes** and **Log** (the workbench log, live while open; **f** opens it). "background" = Jupyter says idle but the notebook's threads or processes are still working.
- **Settings:** the selected instance's backend, profile, front end, port, workspace, start folder; folded panels for container limits, **Packages** (pixi, see below) and **Data folders** (add/remove, read-only, where Jupyter opens). You can switch backend while the instance is stopped; then build (**b**) the new backend's env or image before starting.
- **GDL Tools:** Free disk space (shortcut **k**): pixi cache, unused envs and images, leftovers of deleted instances — you pick.
- **GDL Activity:** what the manager itself does: builds, locks, deletes, clean-ups.
- **GDL Settings:** settings for the manager itself, for every instance: where pixi puts environments (in the checkout, pixi's cache folder, or a folder of yours), the container runtime (auto, Podman or Docker) and the theme.



**Delete** (**d**) removes the instance together with its files: its pixi env or container image (unless another instance shares it), a service's data volume, and `.gdl/<name>`. Tick *Keep these files on disk* to only forget the instance. **Free disk space** (GDL Tools tab, or **k**) lists what can go without affecting any instance (pixi download cache, unused envs and images, leftovers of deleted instances) with sizes; you pick. Workspace and data folders are never touched.

Jupyter keeps running after you quit the manager.

### Your own mix of packages (pixi)

A profile is a list of *bundles* (GIS, maps, databases, R, …). **Settings → Packages** shows them all with the profile's ticked: tick or untick bundles, and type any extra conda-forge package (`qgis`, `pyproj>=3.7`) or PyPI one (`pypi:viewinline`). **Apply…** gives this instance its own environment (locked for this machine, keeping the versions it already has) and rebuilds it. Other instances on the same profile are not affected. **Back to the profile…** returns it to the shared environment. Start `minimal` and add only what you need, or add a front end: the Front end choice follows the bundles (tick `jupyter` or `marimo`). Container workbenches keep their profile's packages for now.

```bash
pixi run gdl -i pinhel packages                                  # show bundles + extras
pixi run gdl -i pinhel packages --bundles=+db,-leafmap --extras="qgis pypi:viewinline"
pixi run gdl -i pinhel packages --reset                          # back to the profile
```

A recipe exported from such an instance carries the choice along.

### GUI apps: QGIS and GRASS GIS (pixi env only)

The wizard's **GUI apps** section makes an instance for **QGIS** (latest), **QGIS LTR** or **GRASS GIS**. There's nothing to start: **Open** (**a**, or *Open QGIS* in Overview) installs it the first time and opens the app; it gets the workspace, data folders and service URLs like a notebook does. Overview shows the installed version; **Check for updates** asks conda-forge, **Update** (**u**) moves to the newest release of the same line (LTR stays LTR). To switch LTR ↔ latest, change the profile in Settings and Build. The apps use your normal QGIS/GRASS settings and plugins unless *App settings* says *Own for this instance*. **Add to app menu** (Overview, Linux) puts the app in your desktop's application menu with its own icon; clicking it opens the app (installing it the first time). **Remove from app menu** takes it out again, and so does deleting the instance. CLI: `pixi run gdl -i qgis app` opens it, `pixi run gdl -i qgis menu [--remove]`. QGIS LTR (Qt 5) runs through XWayland. On Linux, GUI apps get your system's `libdrm` so the env can use your Mesa driver for OpenGL (3D map view) and OpenCL (QGIS → Settings → Options → Acceleration); `OCL_ICD_VENDORS` and `RUSTICL_ENABLE` are set for Mesa's OpenCL (AMD → radeonsi, Intel → iris) unless you set them.

You can also tick `qgis`, `qgis-ltr` or `grass` into any pixi workbench (Settings → Packages) and open the app next to JupyterLab. QGIS and GRASS together in one environment only solve with QGIS LTR, and QGIS then drops to 3.40; for the newest of both, use two instances. QGIS LTR comes from main conda-forge (the 3.44 line), not the `qgis_ltr` label: that label is served without conda-forge's fast CDN and is too slow to download. On macOS (Apple Silicon) conda-forge has no QGIS 4 yet (latest = 3.40) and no 3.44 LTR that installs.

### Moving an environment to another machine

**Export recipe…** (Overview, or **e**) saves the selected workbench's environment as one plain-text file, `~/<name>.gdlenv.toml`: its settings and the exact version of every package (no data, no machine paths). On the other machine: **n** → *From a recipe file*, pick the file, fill in the workspace and a path for each data folder it names; the manager builds the same environment from it. The imported instance gets its own environment, so other instances there are not affected.

```bash
pixi run export ~/pinhel.gdlenv.toml                     # scripting: export the default instance
pixi run import ~/pinhel.gdlenv.toml --name pinhel --workspace ~/work --data ccdrn=/media/disk/CCDRN
```

For a container workbench the recipe carries the image tag; the other machine rebuilds it from the same locks.

For scripts, the same operations are pixi tasks:

```bash
pixi run start | stop | restart | status | url | open | logs | shell
pixi run build [--profile lab] [--no-cache]
pixi run lock [lab ...]
pixi run gdl -i pinhel start          # any command, for a named instance
```

## Settings: `geodatalab.toml`

The manager edits it, and you can too. See [`geodatalab.example.toml`](geodatalab.example.toml). It isn't committed.

```toml
backend = "pixi"
profile = "lab"
port = 8888
workspace = "/home/me/projects"

[[data]]
name = "ccdrn"
path = "/media/disk1/CCDRN"
ro = true

[instance.pinhel]     # another workbench: only what differs
port = 8890
profile = "kitchen"

[gdl]                 # the manager itself (GDL Settings)
runtime = "podman"    # "" = auto
theme = "nord"
```

Where pixi puts environments isn't in this file: it is pixi's own `detached-environments` in `.pixi/config.toml`, so it works before the manager can start.

A `.geodatalab` file from the old `geodatalab.sh` is converted automatically on first run, and the old file is kept as `.geodatalab.bak`.

## Backends

| Backend | What runs | Notes |
|---------|-----------|-------|
| `container` | Podman (preferred) or Docker image on `debian:trixie-slim` | Full stack incl. GRASS, SAGA, PDAL, lasR. Linux, macOS (Docker Desktop / Podman machine), Windows |
| `pixi` | conda-forge environment, Jupyter as a host process | No container runtime or root. Linux x86-64, Apple Silicon Macs, Windows x64. **No SAGA yet** (not on conda-forge) and no pylasr (lasR from Python; the R lasR is in `forestry`) |

**R and Julia on macOS and Windows:** conda-forge has no Julia for macOS or Windows, and its R lidR is Linux-only. So on pixi, `institute`, `r+julia` and `forestry` run on Linux only; on a Mac or a Windows PC, use the container backend for them. The wizard greys out a backend that can't work and says why.

`pixi.toml` is generated from the same `requirements/profiles.toml` the image uses, so you can also skip the manager: `pixi run -e lab jupyter lab`.

**Remote workbench:** clone it on the server, then `ssh box 'cd geodatalab && pixi run start'` and `ssh -L 8888:localhost:8888 box`.

## Services: PostGIS and friends

Next to workbenches, the manager runs ready-made **service containers** from templates in [`templates/`](templates/). Press **n**, pick a service under *Run a service* (for example **PostGIS**) and an image variant (Debian or Alpine). Then press **s** to start it.

![Step 2 of the wizard for a PostGIS service](images/tui2.png)

- Every container joins the `geodatalab` network, where instances reach each other **by name**: `postgresql://gis:…@gisdb:5432/gis`.
- Services publish their port on `127.0.0.1`, so pixi workbenches, QGIS and other desktop apps use `localhost:<port>`.
- Every workbench gets each service's address as `GDL_SERVICE_<NAME>`, already right for where it runs:

```python
import os, geopandas as gpd
from sqlalchemy import create_engine
eng = create_engine(os.environ["GDL_SERVICE_GISDB"])
gdf.to_postgis("parcels", eng)            # psycopg2 + GeoAlchemy2 are in every GIS profile
```

- **Settings** sets the image, port, environment and `shm_size` (PostGIS starts with 1 GB instead of Docker's 64 MB). The password is generated per instance.
- Data lives in a named volume (`geodatalab-<name>-data`). Deleting the instance removes it too, unless you tick *Keep these files on disk*; a kept volume shows up later under **Free disk space** (GDL Tools).
- **Shell** (`h`) opens `psql`. **Update** (`u`) pulls a newer image.
- Works with Docker and Podman. Your own templates go in `templates.d/`, which isn't committed.

Workbenches also get `shm_size` in Settings (useful for Dask).

## Workspace & data folders

Every backend shows the folders in the same place:

```
workspace/        -> your workspace (read-write)
data/<name>/      -> each data folder (read-only is enforced on the container backend)
```

Notebooks stay portable across backends:

```python
import os
from pathlib import Path
dem = Path(os.environ["GDL_DATA"]) / "ccdrn" / "dem.tif"   # or os.environ["GDL_DATA_CCDRN"]
```

## Profiles

| Profile | Contents | Runs on |
|---------|----------|--------------|
| `minimal` | Just Python + pip, no front end: add what you need and work in the shell | anywhere |
| `kitchen` | Python GIS + scikit-learn, scikit-image, xarray-spatial, PySAL (libpysal, esda, mgwr, momepy) + JupyterLab + JupyterGIS + DuckDB + whitebox | anywhere |
| `lab` | kitchen + GRASS GIS + SAGA GIS + netCDF4 + h5py *(default)* | anywhere |
| `institute` | lab + R + Julia + rpy2 | pixi: Linux · container: anywhere |
| `r+julia` | JupyterLab + R + Julia only | pixi: Linux · container: anywhere |
| `remote-sensing` | Satellite imagery: STAC catalogues (pystac-client, odc-stac), spectral indices (spyndex), Google Earth Engine (earthengine-api, geemap), ML, netCDF/HDF5 | anywhere |
| `data` | Data wrangling: DuckDB (+ CLI and the spatial, pdal and raster extensions), polars, pyarrow, pyogrio, dask-geopandas, PostGIS; terminal tools visidata and viewinline (rasters and vectors drawn in the terminal) | anywhere |
| `climate` | Climate and weather: netCDF, GRIB (cfgrib), zarr, cf-xarray, MetPy, Cartopy | anywhere |
| `urban` | Networks and urban form: OpenStreetMap (osmnx, quackosm, pyrosm), networkx, pandana, PySAL, momepy | anywhere |
| `cartography` | Maps to show: leafmap, lonboard, contextily basemaps, mapclassify | anywhere |
| `teaching` | Light: JupyterLab + Python GIS + maps + leafmap, quick to install on any laptop | anywhere |
| `forestry` | Lidar (laspy, LAZ, PDAL), forest structure (pyforestscan, detectree), terrain and hydrology (pysheds, xarray-spatial, pytopocomplexity, dsm2dtm), satellite imagery (STAC, spectral indices), whitebox, DuckDB with point clouds and rasters; R with **lidR**, **lasR**, terra, RStoolbox, ForestTools, rGEDI, rgeomorphon | pixi: Linux · container: anywhere |

"anywhere" = on both backends, on Linux x86-64, Apple Silicon Macs and Windows x64. Sizes on disk, for scale: `kitchen` ~1.9 GB, `lab` ~2.5 GB, `institute` ~4.3 GB.

## Reproducible builds and updates

[`requirements/profiles.toml`](requirements/profiles.toml) lists what goes in: profiles are made of bundles (GIS, plots and maps, databases, GRASS, R, …), and everything else is generated from it. The lock files pin exact versions: `requirements/locks/*.lock` for the image, `pixi.lock` for pixi. Builds install from the locks; **Lock** (`l`) re-resolves to the latest versions and **Update** (`u`) re-locks, rebuilds and restarts. Commit the lock files.

## Front ends

How you work with a workbench, set per instance in **Settings**. A profile offers the front ends it has packages for.

| Front end | What starts |
|-----------|-------------|
| `jupyterlab` | JupyterLab *(default)* |
| `marimo` | [marimo](https://marimo.io): reactive Python notebooks, saved as plain `.py` files. In every profile that has JupyterLab |
| `none` | Nothing: use the shell (**h**) or VS Code Dev Containers. The only one in `minimal` |

Settings from before front ends are converted: `mode = "lab"` → `jupyterlab`, `idle` → `none`.

## Terminal tools

For work in the shell (**h**, which already has the workspace, the data folders and `GDL_SERVICE_*` set), with any front end or none:

| Tool | What it does | Where |
|------|--------------|-------|
| GDAL (`gdalinfo`, `ogr2ogr`, `gdalwarp`, …) | Inspect, convert and reproject rasters and vectors | Every image; on pixi every profile but `minimal`, `teaching` and `r+julia` |
| PDAL (`pdal info`, `pdal pipeline`, …) | Point-cloud pipelines | Same as GDAL |
| [visidata](https://www.visidata.org) | Browse and filter tables (CSV, Parquet, SQLite, …) in the terminal | `data` |
| [viewinline](https://pypi.org/project/viewinline/) | Draws rasters, vectors and tables right in the terminal, also over ssh | `data` |
| `duckdb` | SQL on files from the shell; same version and extensions as the Python package | `data`, `forestry` (on pixi: Linux and macOS) |

**DuckDB extensions.** In `data` and `forestry`, DuckDB comes with [spatial](https://duckdb.org/docs/extensions/spatial/overview), [pdal](https://github.com/ahuarte47/duckdb-pdal) (read point clouds: LAS/LAZ, COPC, …) and [raster](https://github.com/ahuarte47/duckdb-raster) installed during the build, so `LOAD pdal;` works offline, from Python or the CLI:

```sql
LOAD pdal; LOAD spatial;
SELECT count(*), avg(Z) FROM PDAL_Read('/gdl/data/lidar/tile.laz');
```

viewinline uses `chafa` to draw in kitty, Ghostty and most Linux terminals (iTerm2 works without it). `chafa` is in the image and in pixi on Linux and macOS; Windows has no build. On pixi you can add just the ones you want to any workbench, `minimal` included: tick `cli` or `duckdb` in Settings → Packages, or type `visidata` as an extra package.

## Environment variables

| Variable | Effect |
|----------|--------|
| `JUPYTER_TOKEN` | Fixed auth token (unset = auto-generated) |
| `GDL_INSTANCE` | Same as `-i <name>` |
| `GDL_BACKEND` | One-off backend override |
| `GDL_RUNTIME` | `podman` or `docker` for this run (overrides GDL Settings; default: podman if installed, else docker) |
| `GDL_BIND` | Workbench listen address, pixi and container (default `127.0.0.1`; `0.0.0.0` = reachable from the network, token-protected) |
| `GDL_CONFIG` | Use another settings file |

## VS Code Dev Containers

`.devcontainer/` uses the same compose files as the manager, so VS Code sees the same `/gdl/workspace` and `/gdl/data/<name>`. Build the image first, then **Reopen in Container**. The container starts with front end `none` (nothing but a shell). The Python interpreter and kernels are at `/venv`.

## Build notes

- Multi-stage image: compiled in a builder stage, runtime libraries only in the final image
- SAGA and GRASS Python APIs come from Debian packages and are bridged into the venv through a targeted `.pth` (PEP 668-safe). The build fails if they can't be imported
- Smoke test: in **Shell** (`h`), run `python /opt/geodatalab/smoke.py` (container) or `python tests/smoke.py` from the repo (pixi)
- Tests for the manager: `pixi run test`

## To do

- [ ] **GUI apps, tried for real:** build and open QGIS, QGIS LTR and GRASS GIS on Linux, macOS and Windows.
- [ ] **Custom environments:** a "pixi environment (custom)" choice in the wizard: start empty, pick the channels, set a command to run.
- [ ] **Packages picker:** tick single packages inside a bundle, search conda-forge from the panel.
- [ ] **Images for the new profiles** (remote-sensing, data, climate, urban, cartography, teaching), built when someone needs them.
- [ ] **Snapshots:** keep an environment before changing it and go back to it (History tab).
- [ ] **Stacks:** services made of several containers, starting with G3W-SUITE (PostGIS + QGIS Server + web client).
- [ ] **Agent-friendly CLI:** `--json` output, `gdl exec`, `gdl info`.
- [ ] **SAGA on pixi** (needs a conda-forge recipe) and **pylasr on pixi**.
- [ ] **Remote use:** `--host` to start a workbench over ssh and open the tunnel.
- [ ] **Update geodatalab itself** from the manager: see that a newer version exists, pull it, regenerate and re-lock what changed, and tell which instances need a rebuild.
- [ ] **Nix backend.**
- [ ] **More platforms:** Linux ARM and Intel Macs on pixi; R and Julia profiles on macOS and Windows.

## Inspiration

Ideas were borrowed, with thanks, from:

- [lazydocker](https://github.com/jesseduffield/lazydocker) and [lazygit](https://github.com/jesseduffield/lazygit): one keyboard-driven screen for everything, a key per action in the footer
- [btop](https://github.com/aristocratos/btop): the Monitor tab's graphs
- [harlequin](https://github.com/tconbeer/harlequin): a Textual TUI that feels like an app
- [podman-tui](https://github.com/containers/podman-tui): a terminal UI for Podman, local or remote
- [dtop](https://github.com/StakeSquid/dtop): container stats, log filtering and inspection in Textual
- [LayerSmith](https://github.com/r0lfi/layersmith): reproducible, digest-pinned image builds and offline exports
- [OSGeo4W](https://trac.osgeo.org/osgeo4w/): picking GIS packages from a curated list
