# Your own packages

> [!NOTE]
> pixi workbenches only, for now. Container workbenches stick to their profile.

![Settings → Packages](../images/shots/settings-packages.webp)

**Settings → Packages** lists all the bundles, with the profile's ones ticked. Tick, untick, and add single packages under *Extra packages*: a name, a version if you care (`3.7` means any 3.7.x; `>=3,<4` and `==3.7.1` work too), and [conda-forge](https://conda-forge.org) or [PyPI](https://pypi.org). Can't remember the exact name? **Search…** looks it up on conda-forge, part of the name is enough.

Each package gets a row with the version it ended up with. **Remove** crosses one out, press it again and it's back. Nothing actually happens until **Apply…**. Then the workbench's environment is solved again (locked for this machine, keeping the versions it already had) and rebuilt. Other workbenches on the same profile don't notice a thing. **Back to the profile…** undoes the whole adventure.

Some bundles drag in others (`lidr` and `rpy2` need `r`), and the picker ticks those for you. A nice way to start is `minimal` plus only what you need; tick `jupyter` or `marimo` if you want a front end.

Every Apply is recorded in [History](../guide/history.md) with the versions that moved, and can be undone.

From a terminal:

```bash
gdl -w forest packages --bundles=+db,-leafmap --extras="qgis pypi:viewinline"
gdl search geopand        # find a conda-forge package
```
