# GUI apps: QGIS and GRASS GIS

The wizard has a **GUI apps** section for **QGIS**, **QGIS LTR** and **GRASS GIS** (pixi only). These have nothing to start. **a** (or *Open* in Overview) installs the app the first time and opens it, with your workspace, data folders and database addresses set, same as a notebook gets.

Overview shows the version. *Check for updates* asks conda-forge, and **u** moves to the newest release of the same line, so LTR stays LTR. The apps use your usual QGIS/GRASS settings and plugins unless you give the workbench its own (*App settings*). On Linux, *Add to app menu* puts it in your desktop menu, icon and all.

You can also tick `qgis`, `qgis-ltr` or `grass` into any pixi workbench and have the app next to JupyterLab. QGIS and GRASS only agree to share an environment with QGIS LTR, so for the newest of both, make two workbenches and link them: in the QGIS one, Settings → **GRASS tools in QGIS** → *Use GRASS from …*. QGIS's Processing toolbox then has every GRASS tool (r.\*, v.\*, i.\*…), each run in the GRASS workbench's own environment, so their libraries never clash. Build the GRASS one first; rename it and the link follows (Linux and macOS: QGIS on Windows only looks in its own folder). Apple Silicon Macs don't have QGIS 4 on conda-forge yet (3.40 is the latest there).

![Overview of a QGIS workbench](../images/shots/overview-qgis.webp)

![Settings → GRASS tools in QGIS](../images/shots/settings-grass.webp)

A walkthrough: [QGIS with every GRASS tool](../use-cases/qgis-grass.md).
