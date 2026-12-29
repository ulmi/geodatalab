# Overview and Monitor

## Overview

Everything about the selected workbench at a glance: state, URL, workspace and data folders, versions, when it was last built and how long that took. Click **▣** after a value to copy it. The buttons below do the same as the keys.

![Overview of a running workbench](../images/shots/manager.webp)

For GUI apps, Overview shows the app's version, *Check for updates* and *Add to app menu*; for a QGIS workbench also where its GRASS tools come from.

![Overview of a QGIS workbench](../images/shots/overview-qgis.webp)

## Monitor

CPU and memory of **this workbench only**: its front end, shells, `gdl exec` scripts and GUI apps, with everything they start. CPU is scaled to the container's CPU limit if it has one, else to all cores; memory to the container's limit, else your RAM.

![Monitor while a script runs](../images/shots/monitor.webp)

- **Notebooks** (JupyterLab): each open notebook with its kernel's state, CPU and memory. A kernel Jupyter calls "idle" that still uses CPU (a thread it started, say) shows as **background**.
- **Processes**: every process of the workbench, busiest first.
- **Log**: the workbench's log, live, while the panel is open.

Monitor only measures while you look at it.
