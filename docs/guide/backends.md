# Backends

| Backend | What runs | Good to know |
|---------|-----------|--------------|
| `pixi` | A conda-forge environment, Jupyter as a normal process | No container runtime, no root. Linux x86-64, Apple Silicon Macs, Windows x64. No SAGA yet (it's not on conda-forge) |
| `container` | A Podman or Docker image on Debian trixie | Everything, SAGA and lasR included. Linux, macOS, Windows |

On pixi, `institute`, `r+julia` and `forestry` are Linux only (conda-forge has no Julia for macOS or Windows, and R's lidR is Linux only), so use the container there. The wizard greys out what can't work and tells you why. You can switch a workbench's backend in Settings while it's stopped, then Build.

Remote box? Install it there and reach it through ssh: see [geodatalab on a remote machine](../use-cases/remote.md).

[VS Code Dev Containers](https://code.visualstudio.com/docs/devcontainers/containers) work too: `.devcontainer/` uses the same compose files, so VS Code sees the same `/gdl/workspace` and `/gdl/data/<name>`. Build the image, then *Reopen in Container*.
