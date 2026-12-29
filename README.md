<p align="center">
  <img src="images/logo_nobg.png" width="350" alt="geodatalab">
</p>

<h1 align="center">geodatalab</h1>

<p align="center">
  A "Swiss army knife" GIS workstation, as small as you need: Python GIS, GRASS, QGIS, R, lidar and PostGIS,<br>
  in containers or pixi environments. Headless or not, on Linux, macOS and Windows.
</p>

<p align="center">
  <a href="https://ulmi.github.io/geodatalab/"><b>Documentation: ulmi.github.io/geodatalab</b></a>
</p>

---

You don't have to set it up by hand every time: Python GIS, [GRASS](https://grass.osgeo.org), [R](https://www.r-project.org), lidar tools, databases, the usual suspects, served through [JupyterLab](https://jupyter.org), [marimo](https://marimo.io), [QGIS](https://qgis.org) or a plain shell. A small terminal app (the **manager**) creates and runs them. You can have several of these **workbenches** going at once, each with its own packages, folders and port, and they don't step on each other's toes.

It runs either in a container ([Podman](https://podman.io) or [Docker](https://www.docker.com)) or in a [pixi](https://pixi.sh) environment, which needs neither a container runtime nor root. Your workspace and data folders show up in the same place on both, so a notebook doesn't care which one it's on.

Every workbench has its own lock with the exact version of every package, so updating one never drags the others along, and a project you park for six months still builds the same when you come back. Or if you are about to break something, just take a snapshot first.

**[Documentation](https://ulmi.github.io/geodatalab/):** [get started](docs/get-started.md) · [use cases](docs/use-cases/README.md) · [the manager](docs/guide/manager.md) · [command line](docs/code/cli.md) · [what's new](CHANGELOG.md)

## About

This grew out of several projects, cause I was tired of setting up every machine again and juggling what each project needed. I also wanted to come back to a hibernating project after several months and find it still working, not broken by newer packages, and also cause I'm sort of an "Evel Knievel" distro hopper, so my setup has to survive the next jump.

The project was already somehow working, but scattered and held together with a lot of tape. Now, with the "advent" of AI, it came to fruition, and it's somewhat ready for the public.

## Install

One line, about two minutes, no administrator rights. Open a terminal and paste:

```bash
# Linux / macOS (not tried on macOS yet)
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
```

```powershell
# Windows, in PowerShell (not tried on Windows yet)
irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
```

You get **GeoDataLab** in your app menu and a `gdl` command. Run the line again to update.

> **Don't trust a script from the internet?** Good. [Read it first](install.sh) (what it does is listed at the top, and it stays inside your home folder), or install by hand:

```bash
curl -fsSL https://pixi.sh/install.sh | sh      # pixi; Windows: irm -useb https://pixi.sh/install.ps1 | iex
git clone https://github.com/ulmi/geodatalab.git
cd geodatalab
pixi run gdl          # opens the manager
```

Never opened a terminal, or want to [uninstall](docs/get-started.md#updating-and-uninstalling)? [Get started](docs/get-started.md) goes step by step.

## First workbench

Press **n** and the wizard asks what you want, how it should run and a name. When it's built, **s** starts it and **o** opens it.

![Creating a forestry workbench: pick what you want, how it runs, a name](docs/images/new-workbench.gif)

Everything has a key, and **?** shows them all if you forget (I do).

![The manager: workbenches on the left, the selected one's Overview on the right](docs/images/shots/manager.webp)

## What you can do with it

| You want to… | Walkthrough |
|---|---|
| Try a new package or a newer QGIS, and undo it if it breaks something | [Try a package](docs/use-cases/try-a-package.md) |
| Stop a project now and find it working in a year | [Park a project](docs/use-cases/park-a-project.md) |
| Keep a project's layers in PostGIS, next to your notebooks and QGIS | [PostGIS for a project](docs/use-cases/postgis.md) |
| Use the newest QGIS with every GRASS tool in the Processing toolbox | [QGIS + GRASS](docs/use-cases/qgis-grass.md) |
| Let Claude Code, Codex or Cursor run the analysis in your workbench: it reads what's installed, runs code next to your data and reports back, and it can't touch your data or environments | [Work with a coding agent](docs/use-cases/agent.md) |
| Run it on a server with the big disks and use it from your laptop: Jupyter or marimo in the browser through ssh, or notebooks in VSCodium with the kernel on the server | [On a remote machine](docs/use-cases/remote.md) |
| Get every building in your city from Microsoft's footprints (one tile, one DuckDB file) and ask it questions in SQL | [Every building in a city](docs/use-cases/buildings.md) |
| Turn a folder of lidar tiles into a canopy height model, in R (lidR) or Python (PDAL), and batch it from the terminal | [Lidar to a CHM](docs/use-cases/lidar.md) |
| Measure travel times and service areas on the road network, from a local OpenStreetMap file, no downloads at run time | [Road networks from OSM](docs/use-cases/roads.md) |
| Search Sentinel-2 on a STAC catalogue, load only your area and compute an NDVI | [Satellite imagery](docs/use-cases/stac.md) |

## What goes in a workbench

Pick a profile, then add or remove packages if you like:

| Profile | For |
|---|---|
| `minimal` · `teaching` | Starting from almost nothing · a small one for any laptop |
| `kitchen` · `lab` · `institute` | Python GIS · plus GRASS and SAGA · plus R and Julia |
| `forestry` | Lidar, forest structure and terrain, in Python and R (lidR, lasR) |
| `remote-sensing` · `climate` | STAC, spectral indices, Earth Engine · netCDF, GRIB, zarr |
| `data` | DuckDB, polars, PostGIS and terminal tools |
| `urban` · `cartography` | OpenStreetMap and networks · web maps |
| `r+julia` | JupyterLab with R and Julia, no GIS |

Plus **QGIS**, **QGIS LTR** and **GRASS GIS** as desktop apps, and **PostGIS** as a service.

On pixi, `institute`, `r+julia` and `forestry` are Linux only, and SAGA isn't there yet; containers have everything. What's in each one: [Profiles](docs/guide/profiles.md) · [pixi or container?](docs/guide/backends.md)

## Read more

- **Using it:** [workbenches](docs/guide/workbenches.md) · [your own packages](docs/guide/packages.md) · [workspace and data folders](docs/guide/folders.md) · [QGIS and GRASS](docs/guide/gui-apps.md) · [PostGIS](docs/guide/services.md) · [terminal tools](docs/guide/terminal-tools.md)
- **Keeping it working:** [locks and recipes](docs/guide/reproducibility.md) · [history, undo and snapshots](docs/guide/history.md) · [free space and updates](docs/guide/maintenance.md)
- **From code:** [command line](docs/code/cli.md) · [scripts and coding agents](AGENTS.md) · [the settings file](docs/guide/settings.md)
- **The project:** [releases](CHANGELOG.md) · [roadmap](docs/project/roadmap.md) · [development](docs/project/development.md)

## Credits

geodatalab is mostly glue around other people's great work.

**Built on**

- [pixi](https://pixi.sh): installs and locks every environment, and runs the manager itself. The pixi backend is pretty much "let pixi do it".
- [Textual](https://textual.textualize.io) (and [Rich](https://github.com/Textualize/rich) underneath): the whole terminal UI, from the workbench list to the dot-matrix graphs.
- [conda-forge](https://conda-forge.org): where nearly every package comes from.
- [docsify](https://docsify.js.org): renders the [docs](docs/README.md), plain Markdown pages, in the browser.

**Acknowledgments / Inspiration**

- [lazydocker](https://github.com/jesseduffield/lazydocker) and [lazygit](https://github.com/jesseduffield/lazygit): one keyboard-driven screen for everything, a key per action in the footer
- [btop](https://github.com/aristocratos/btop): the Monitor tab's graphs
- [harlequin](https://github.com/tconbeer/harlequin): a Textual TUI that feels like an app
- [podman-tui](https://github.com/containers/podman-tui): a terminal UI for Podman, local or remote
- [dtop](https://github.com/StakeSquid/dtop): container stats, log filtering and inspection in Textual
- [LayerSmith](https://github.com/r0lfi/layersmith): reproducible, digest-pinned image builds and offline exports
- [OSGeo4W](https://trac.osgeo.org/osgeo4w/): picking GIS packages from a curated list

## License

[MIT](LICENSE)
