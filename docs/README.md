<div class="hero">
  <img src="images/logo.png" alt="" class="hero-logo">
  <h1 class="hero-title">GeoDataLab</h1>
  <p class="hero-tag">A "Swiss army knife" GIS workstation, as small as you need: Python GIS, GRASS, QGIS, R, lidar and PostGIS, in containers or pixi environments.<br>Headless or not, on Linux, macOS and Windows.</p>
  <p class="hero-release">v0.6 · Strange Brew</p>
</div>

You don't have to set it up by hand every time: the usual suspects come ready, served through [JupyterLab](https://jupyter.org), [marimo](https://marimo.io), [QGIS](https://qgis.org) or a plain shell. A small terminal app, the **manager**, creates and runs them.

**The usual suspects:** [GRASS](https://grass.osgeo.org) · [GDAL](https://gdal.org) · [PDAL](https://pdal.io) · [GeoPandas](https://geopandas.org) · [DuckDB](https://duckdb.org) · [PostGIS](https://postgis.net) · [SAGA GIS](https://saga-gis.sourceforge.io) · [WhiteboxTools](https://www.whiteboxgeo.com) · [lidR](https://github.com/r-lidar/lidR) · [R](https://www.r-project.org) · [Julia](https://julialang.org), on top of [pixi](https://pixi.sh), [conda-forge](https://conda-forge.org), [Podman](https://podman.io) or [Docker](https://www.docker.com). More thanks in the [credits](project/credits.md).

One line on Linux, macOS, or Windows, then open **GeoDataLab** from your app menu.

<!-- tabs:start -->

#### **Linux**

**Open a terminal:** look for *Terminal* in your app menu (or press Ctrl+Alt+T).

```bash
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
```

#### **macOS**

**Open a terminal:** press Cmd+Space, type `Terminal`, press Enter.

```bash
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
```

#### **Windows**

**Open a terminal:** press the Windows key, type `PowerShell`, press Enter.

```powershell
irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
```

<!-- tabs:end -->

> [!WARNING]
> **"_pasting a script from the internet into a terminal...hmmmm!!_"** Yeah, but you can check it first (it changes nothing outside your home folder), download it, read it and see what it does: [install.sh](https://github.com/ulmi/geodatalab/blob/main/install.sh) (Linux and macOS) or [install.ps1](https://github.com/ulmi/geodatalab/blob/main/install.ps1) (Windows). Or skip the script and [install by hand](get-started.md#install-by-hand).


<div class="cards">

- [**Get started**](get-started.md)<br>One line to install, then the wizard. Two minutes.
- [**Use cases**](use-cases/README.md)<br>Packages, PostGIS, QGIS + GRASS, agents, remote; buildings, lidar, OSM, STAC.
- [**The manager**](guide/manager.md)<br>Workbenches, tabs, keys, Monitor, History.
- [**Environments**](guide/profiles.md)<br>Profiles, your own packages, locks and recipes.
- [**From code**](code/agents.md)<br>The command line, JSON output for scripts and agents.
- [**Releases**](project/releases.md)<br>What changed in each version. They're all named after films or other bits of pop culture.

</div>

![The manager](images/shots/manager.webp)
