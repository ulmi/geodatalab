# Roadmap

- [x] ~~**Docs:** a proper user guide (install, each profile, how-tos) with screenshots.~~
- [x] ~~**Docs website:** put the guide online with GitHub Pages.~~
- [x] ~~**GUI apps, tried for real on Linux:** QGIS, GRASS GIS, and GRASS tools in QGIS Processing through a linked workbench.~~
- [ ] **GUI apps, tried for real on macOS and Windows.**
- [x] ~~**Update geodatalab from the manager:** notice there's a new version, pull it, tell which workbenches need a rebuild.~~
- [ ] **SAGA on pixi:** a conda-forge recipe for SAGA GIS ([sent, waiting for review](https://github.com/conda-forge/staged-recipes/pull/36365)). And pylasr on pixi.
- [ ] **Custom environments:** ~~start empty,~~ pick your own channels, set a command to run.
- [ ] **Packages on containers:** a per-workbench image on top of the profile's image.
- [ ] **Packages picker:** tick single packages inside a bundle.
- [ ] **Images for the newer profiles** (remote-sensing, data, climate, urban, cartography, teaching), built when someone needs one.
- [ ] **Stacks:** services made of several containers, starting with [G3W-SUITE](https://g3wsuite.it) (PostGIS + QGIS Server + web client).
- [x] ~~**Agents in workbenches, the core:** let coding agents (Claude Code, Codex, …) use a workbench as their geospatial toolbox instead of downloading stuff into throwaway envs: `gdl exec`, `gdl info --json`, `AGENTS.md`.~~
- [ ] **Agents in workbenches, the rest:** an `AGENTS.md` guide written into a project (`gdl agent`), and an "agent sandbox" in the wizard (container backend: it only sees the workspace and data). An MCP server only if an agent without a shell ever needs one.
- [ ] **Remote use:** `--host` to start a workbench over ssh and open the tunnel.
- [ ] **[Nix](https://nixos.org) backend.** maybe.
- [ ] **More platforms:** Linux ARM and Intel Macs on pixi; R and Julia profiles on macOS and Windows.
