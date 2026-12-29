# Terminal tools

For the shell (**h**, which already has the workspace, data folders and `GDL_SERVICE_*` set), or one at a time with `gdl exec -- …` (see [Command line](../code/cli.md)):

| Tool | What it does | Where |
|------|--------------|-------|
| [GDAL](https://gdal.org) (`gdalinfo`, `ogr2ogr`, …), [PDAL](https://pdal.io) | Poke at, convert and reproject rasters, vectors and point clouds | Every image; pixi profiles with GIS |
| [visidata](https://www.visidata.org) | Browse and filter tables (CSV, Parquet, SQLite, …) | `data` |
| [viewinline](https://pypi.org/project/viewinline/) | Draws rasters, vectors and tables right in the terminal, even over ssh | `data` |
| [`duckdb`](https://duckdb.org/docs/api/cli/overview) | SQL on files, with the [spatial](https://duckdb.org/docs/stable/core_extensions/spatial/overview), [pdal](https://github.com/ahuarte47/duckdb-pdal) and [raster](https://github.com/ahuarte47/duckdb-raster) extensions already installed, so they work offline | `data`, `forestry` (no CLI on Windows pixi) |

```sql
LOAD pdal; LOAD spatial;
SELECT count(*), avg(Z) FROM PDAL_Read('/gdl/data/lidar/tile.laz');
```

Want them in another pixi workbench, even `minimal`? Tick `cli` or `duckdb` in Packages.
