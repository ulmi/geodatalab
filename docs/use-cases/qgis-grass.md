# QGIS with every GRASS tool

The newest QGIS, with all of GRASS's tools (r.\*, v.\*, i.\*) in the Processing toolbox, each in its own environment so their libraries never clash.

**You'll use:** two GUI app workbenches, linked. pixi, Linux or macOS.

## 1. Make GRASS first

**n** → under *GUI apps*, **GRASS GIS** → name `grass` → Build.

## 2. Make QGIS

**n** → **QGIS** → name `qgis`. Then Settings → **GRASS tools in QGIS** → *Use GRASS from 'grass'*.

![Settings → GRASS tools in QGIS](../images/shots/settings-grass.webp)

## 3. Open it

**a** (or *Open* in Overview). QGIS opens with your workspace as its folder, the data folders and database addresses set. Processing → Toolbox → **GRASS**.

![Overview of the qgis workbench](../images/shots/overview-qgis.webp)

## Why two workbenches

QGIS and GRASS only share one environment on QGIS LTR. Linked, you get the newest of both, each updated on its own; GRASS's environment costs little extra disk (most files are shared with pixi's cache). Rename the GRASS workbench and the link follows.

## Good to know

- *Check for updates* in Overview asks conda-forge; **u** moves to the newest of the same line (LTR stays LTR).
- *App settings* gives the workbench its own QGIS profile and plugins instead of your usual ones.
- *Add to app menu* (Linux) puts it in your desktop menu, icon and all.
