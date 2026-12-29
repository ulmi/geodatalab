# Development

`requirements/profiles.toml` is where packages are decided; `pixi.toml` and the image's requirement files are generated from it. `pixi.lock` and `requirements/locks/` pin the exact versions new workbenches start from, so commit them. To move that starting point: `pixi run lock <profile> ...` (plain `pixi run lock` only re-locks the selected workbench).

`pixi run test` runs the manager's tests. To check an environment, run `python tests/smoke.py` in its shell (in a container: `python /opt/geodatalab/smoke.py`).

The image is multi-stage. The SAGA and GRASS Python APIs come from Debian packages and are bridged into the venv without breaking PEP 668, and the build fails if they don't import.
