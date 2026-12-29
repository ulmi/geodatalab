# Profiles and front ends

A profile is what goes in a workbench. They're made of bundles (GIS, maps, databases, R, …) and you can tweak them per workbench, see [Your own packages](../guide/packages.md).

| Profile | What's in it | Runs on |
|---------|--------------|---------|
| `minimal` | Python and pip. That's it. Add what you need and live in the shell | anywhere |
| `teaching` | JupyterLab, Python GIS, maps, leafmap. Small, installs fast on any laptop | anywhere |
| `kitchen` | Python GIS, scikit-learn, scikit-image, xarray-spatial, [PySAL](https://pysal.org) (libpysal, esda, mgwr, momepy), JupyterLab, [JupyterGIS](https://jupytergis.readthedocs.io), [DuckDB](https://duckdb.org), [whitebox](https://www.whiteboxgeo.com) | anywhere |
| `lab` | kitchen plus GRASS GIS, [SAGA GIS](https://saga-gis.sourceforge.io), netCDF4, h5py *(default)* | anywhere (SAGA: container only, for now) |
| `institute` | lab plus R, [Julia](https://julialang.org) and rpy2 | pixi: Linux · container: anywhere |
| `r+julia` | JupyterLab with R and Julia, no GIS | pixi: Linux · container: anywhere |
| `remote-sensing` | [STAC](https://stacspec.org) catalogues (pystac-client, odc-stac), spectral indices (spyndex), [Google Earth Engine](https://earthengine.google.com) (earthengine-api, [geemap](https://geemap.org)), ML, netCDF/HDF5 | anywhere |
| `data` | DuckDB (with its CLI and the spatial, pdal and raster extensions), [polars](https://pola.rs), pyarrow, pyogrio, dask-geopandas, [PostGIS](https://postgis.net), plus [visidata](https://www.visidata.org) and [viewinline](https://pypi.org/project/viewinline/) for the terminal | anywhere |
| `climate` | netCDF, GRIB (cfgrib), [zarr](https://zarr.dev), cf-xarray, [MetPy](https://unidata.github.io/MetPy), [Cartopy](https://scitools.org.uk/cartopy) | anywhere |
| `urban` | [OpenStreetMap](https://www.openstreetmap.org) ([osmnx](https://osmnx.readthedocs.io), quackosm, pyrosm), networkx, pandana, PySAL, momepy | anywhere |
| `cartography` | [leafmap](https://leafmap.org), [lonboard](https://developmentseed.org/lonboard), contextily basemaps, mapclassify | anywhere |
| `forestry` | Lidar (laspy, LAZ, [PDAL](https://pdal.io)), forest structure (pyforestscan, detectree), terrain and hydrology (pysheds, xarray-spatial, pytopocomplexity, dsm2dtm), satellite imagery, whitebox, DuckDB with point clouds, and R with **[lidR](https://github.com/r-lidar/lidR)**, **[lasR](https://github.com/r-lidar/lasR)**, terra, RStoolbox, ForestTools, rGEDI, rgeomorphon | pixi: Linux · container: anywhere |

"anywhere" means both backends on Linux x86-64, Apple Silicon Macs and Windows x64. Disk, for scale: `kitchen` is about 1.9 GB, `lab` 2.5 GB, `institute` 4.3 GB.

Front end, per workbench in Settings: **JupyterLab** (default), **marimo** (reactive notebooks that are plain `.py` files, comes with every profile that has JupyterLab) or **none** if the shell (**h**) or VS Code is your thing.
