# Workspace and data folders

Same layout on every backend, so notebooks move between them untouched:

```
workspace/        your workspace (read-write)
data/<name>/      each data folder (read-only is enforced on the container backend)
```

```python
import os
from pathlib import Path
dem = Path(os.environ["GDL_DATA"]) / "ccdrn" / "dem.tif"   # or os.environ["GDL_DATA_CCDRN"]
```

Data folders are added in **Settings → Data folders**.

![Settings → Data folders](../images/shots/settings-data.webp)

- **Read-only** is enforced on the container backend. On pixi it's a promise: geodatalab says so when it matters.
- **Jupyter opens here** makes JupyterLab (or marimo) start in that folder.
- From `gdl exec` and the shell, use the variables: `$GDL_DATA_<NAME>` (capitals, `-` becomes `_`) or `$GDL_DATA/<name>`.

| Variable | Points at |
|---|---|
| `GDL_ROOT` | the folder holding `workspace/` and `data/` |
| `GDL_WORKSPACE` | your workspace |
| `GDL_DATA` | the `data/` folder |
| `GDL_DATA_<NAME>` | one data folder |
| `GDL_SERVICE_<NAME>` | a service's address (PostGIS…) |
