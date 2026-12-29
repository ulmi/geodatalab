# Lidar to a canopy height model

You have a folder of `.laz` tiles and want a canopy height model (CHM) for a forest stand, in R with [lidR](https://github.com/r-lidar/lidR) or in Python with [PDAL](https://pdal.io).

**You'll use:** the `forestry` profile · a read-only data folder · `gdl exec` for the batch run.

> [!NOTE]
> `forestry` runs on pixi on Linux x86-64. On macOS and Windows pick the container backend in step 2 of the wizard; everything below works the same.

## 1. Make the workbench

Press **n**, pick **forestry**, keep JupyterLab, point the workspace at your project folder, name it `forest`. *Build it now* is ticked.

![The wizard with forestry picked](../images/shots/wizard-1.webp)

## 2. Add the tiles as a data folder

Settings → **Data folders** → name `lidar`, the folder with your tiles, tick **read-only**. Inside the workbench the tiles are at `$GDL_DATA_LIDAR` and nothing can write there (enforced on containers).

![Settings → Data folders](../images/shots/settings-data.webp)

## 3. Explore in a notebook

**s** starts it, **o** opens JupyterLab. An R notebook:

```r
library(lidR)
las <- readLAS(file.path(Sys.getenv("GDL_DATA_LIDAR"), "tile_001.laz"))
las <- classify_ground(las, pmf(ws = 5, th = 3))
las <- normalize_height(las, tin())
chm <- rasterize_canopy(las, res = 0.5, algorithm = p2r(subcircle = 0.15))
terra::writeRaster(chm, "chm_tile_001.tif", overwrite = TRUE)
```

Or Python with PDAL:

```python
import json, os, pdal
tile = os.path.join(os.environ["GDL_DATA_LIDAR"], "tile_001.laz")
pipe = pdal.Pipeline(json.dumps([
    tile,
    {"type": "filters.smrf"},                # ground
    {"type": "filters.hag_nn"},              # height above it
    {"type": "writers.gdal", "filename": "chm_tile_001.tif",
     "dimension": "HeightAboveGround", "output_type": "max", "resolution": 0.5},
]))
pipe.execute()
```

## 4. Run all tiles from the terminal

When the notebook does what you want, save it as `chm.R` in the workspace and run it over every tile without opening Jupyter:

```bash
gdl -w forest exec -- Rscript chm.R      # chm.R loops over list.files(Sys.getenv("GDL_DATA_LIDAR"), "\\.laz$")
```

It starts in the workspace with the data folders set, prints what the script prints and returns its exit code, so it fits in a shell loop or cron. **Monitor** shows the CPU and memory it takes.

![Monitor while a script runs](../images/shots/monitor.webp)

## Going further

- `lasR` (container backend) runs whole pipelines over a folder of tiles in one pass.
- DuckDB with the pdal extension does SQL on point clouds: `SELECT count(*), avg(Z) FROM PDAL_Read('…/tile_001.laz')`.
- Before a big update, **History → Snapshot now** with a note.
