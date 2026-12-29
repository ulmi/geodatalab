# A PostGIS database for a project

A database next to your workbench: load layers from notebooks, query them in SQL, open them in QGIS.

**You'll use:** the PostGIS service · a database folder of yours · any workbench.

## 1. Make the service

**n** → under *Run a service*, **PostGIS** → image (Debian or Alpine) and version → optionally a **database folder**. With a folder the data lives there, outside the container: delete the service, make a new one on the same folder, and you're back, password and all.

![Step 2 for PostGIS: image, version, database folder](../images/shots/wizard-postgis.webp)

Name it `gisdb`, **s** to start.

## 2. Use it from a workbench

Every workbench gets the address in `GDL_SERVICE_GISDB`, right for where it runs (container or pixi):

```python
import os, geopandas as gpd
from sqlalchemy import create_engine
eng = create_engine(os.environ["GDL_SERVICE_GISDB"])
gdf = gpd.read_file("parcels.gpkg")
gdf.to_postgis("parcels", eng, if_exists="replace")
gpd.read_postgis("SELECT * FROM parcels WHERE ST_Area(geom) > 1e4", eng)
```

## 3. SQL from the terminal

**h** on the service opens `psql`. Or from a script:

```bash
gdl -w gisdb exec -- psql -U gis -d gis -c 'select postgis_full_version()'
```

## 4. Open it in QGIS

Overview shows the connection address (`localhost`, the port, user and database); the password is in `geodatalab.toml`. A QGIS workbench made by geodatalab has `GDL_SERVICE_GISDB` set too.

## Upgrading

Another PostGIS on the same PostgreSQL is a new image (Settings → Image) + `SELECT postgis_extensions_upgrade();`. A new PostgreSQL major can't open old data: make a new service on another folder and move the data with `pg_dumpall`. geodatalab refuses to start a mismatch rather than let it fail halfway.
