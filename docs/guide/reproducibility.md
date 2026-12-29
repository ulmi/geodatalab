# Reproducibility

This is the whole point, really: set it up once, come back whenever, find it the way you left it.

## Locks

Every workbench has its own **lock**: the exact version of every package, down to the file it was downloaded from and its checksum. A build installs what the lock says. Nothing newer, nothing older, no surprises.

- A new pixi workbench starts from the repo's `pixi.lock`. Its first Build copies its profile's part into `.gdl/<name>/env/pixi.lock`, so it gets the same versions everyone starts with, without waiting for a solver.
- From then on that lock is the workbench's alone. Update one workbench and the others stay exactly where they were.
- Container workbenches work a bit differently: the lock is per profile (`requirements/locks/<profile>.lock`), but each workbench keeps the image it was built with, tagged `geodatalab:i-<name>`, so building the profile again for someone else doesn't swap it under you.

Three keys decide when versions move:

| Key | What it does |
|-----|--------------|
| **b** Build | Installs exactly what the lock says. Safe: nothing changes |
| **l** Lock | Asks for the newest versions that fit and writes a new lock. Installs nothing yet |
| **u** Update | Lock, then Build, then a restart if it was running |

If geodatalab itself changed in the meantime (a newer version added a package or a pin to the profile), Build still sticks to your lock and just tells you. Lock or Update brings the change in when you want it.

## Recipes

**Export recipe…** (Overview, or **e**) writes the environment to one small text file, `~/<name>.gdlenv.toml`: settings plus the whole lock, no data and no paths from your machine. Keep it with the project. On another machine, or a year later: **n** → *From a recipe file*, say where the workspace and data folders are, and it builds the same thing.

It even works when that geodatalab no longer has the recipe's profile: the lock is the whole environment, only extras like CRAN packages aren't added again (it tells you). Two catches. If you changed the workbench in Packages, its lock is for your kind of machine only, so a Linux recipe won't build on a Mac. And a container recipe only remembers the image tag: if that image is gone, it rebuilds from today's locks.

## What isn't locked

- The Debian packages inside the container image (GRASS, SAGA, system libraries) follow Debian trixie's updates.
- CRAN packages (`forestry`) and DuckDB extensions are whatever is current when you build.
- The base image isn't pinned to an exact digest (yet).
- Anything you `pip install` by hand.

So the pixi and Python side is exact, and the container's system layer can drift a little.

See also [History, undo and snapshots](../guide/history.md).
