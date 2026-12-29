# History, undo and snapshots

![History](../images/shots/history.webp)

The **History** tab lists everything that changed in a workbench, newest first:

- **packages**, after every Build, Lock, Update, Packages change, Restore or Undo, with exactly which versions moved (`~ qgis 4.4.0 → 4.4.1`, `+ pyqt6-webengine 6.11.0`);
- **settings**: data folders added, removed or switched to read-only, profile, front end, workspace, port, limits, GRASS link, rename;
- **snapshots** taken or deleted.

A package change marked **↶** can be undone: **Undo…** shows what it would put back, then rebuilds the environment as it was before. The undo is in History too, so you can redo it. Every package change keeps what Undo needs: a few hundred KB of text on pixi (the newest 20 are kept), the old image on containers (the newest 2, since images are big; Free disk space doesn't offer them). Passwords never go into History, and neither do your workspace and data files: it records where the folders point, not what's in them. From a terminal: `gdl history`, `gdl undo ID`.

## Snapshots

1. **History → Snapshot now**, with a note if you like ("before the QGIS update").
2. Later, highlight a snapshot to see what going back would add, remove or change.
3. **Restore…** puts exactly those versions back and rebuilds. Only that workbench is affected.

Undo covers the last change; a snapshot is for a state you want to keep by name ("the one that worked for the thesis"), however many updates later.

Snapshots happen only when you ask. They keep the environment, not your workspace or data, and not stuff you `pip install`ed by hand (it tells you which). On the container backend a snapshot is just another tag on the image, so it costs almost nothing. From a terminal: `gdl snapshot --label "…"`, `gdl history`, `gdl restore ID`.
