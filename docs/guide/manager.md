# The manager

![The manager: workbenches on the left, the selected one on the right](../images/shots/manager.webp)

Workbenches on the left, the selected one on the right. Everything has a key, and **?** shows them all if you forget (I do).

| Tab | What's there |
|-----|--------------|
| **Overview** | State, URL, folders, versions, when it was last built. Click **▣** next to a value to copy it. Rename (**F2**), Duplicate and Export recipe live here too |
| **Monitor** | CPU and memory of this workbench only: its front end, shells, `gdl exec` scripts and GUI apps. Its notebooks (idle, busy, or "idle" but secretly still crunching), their processes, the live log |
| **Settings** | Backend, profile, front end, port, workspace, container limits, **Packages** and **Data folders** |
| **History** | Everything that changed in the workbench (packages, settings, data folders, snapshots); undo a package change, restore a snapshot |
| **GDL Tools** | Free disk space (**k**): pixi cache, unused envs and images, leftovers. You pick what goes. **Update geodatalab**: see [Free space and updates](../guide/maintenance.md) |
| **GDL Activity** | What the manager is up to (builds, locks, deletes), with a progress bar |
| **GDL Settings** | Where pixi puts environments, Podman or Docker, notifications, theme |

## The list

Each row is a workbench or a service: its name, kind (pixi, container or a service like postgis), port and state. States you'll see: **running** / **healthy** (a front end answers), **stopped**, **ready** (built, nothing to start), **not built**, **closed** / **app open** (GUI apps).

Above the list, **↕** sorts it and **/** filters it. If a long build finishes while you're off doing something else, you get a nudge, and a desktop notification if it took over a minute.

## Keys

**?** shows every key and what each tab is for.

![Help: keys and tabs](../images/shots/help.webp)

| Key | Does | Key | Does |
|---|---|---|---|
| **s** | Start | **n** | New |
| **x** | Stop | **d** | Delete |
| **r** | Restart | **F2** | Rename |
| **o** | Open in the browser | **e** | Export recipe |
| **c** | Copy URL | **a** | Open the GUI app |
| **h** | Shell inside it | **k** | Free disk space |
| **b** | Build | **/** | Filter the list |
| **l** | Lock | **f** | Follow the log |
| **u** | Update | **q** | Quit |

## Quitting

Quitting the manager doesn't stop Jupyter, so a long notebook keeps going. If you'd rather it did, set Settings → **When gdl quits** → *Stop it* for that workbench; Overview then says so. Quitting while others still run asks once: leave them running, stop them all, or cancel. If the terminal just closes, only the ones set to stop are stopped. GUI apps are never closed: they're your windows. With two managers open, the one that quits stops what's set to stop.
