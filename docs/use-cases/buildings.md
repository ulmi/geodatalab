# Every building in a city

Microsoft's [Global ML Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints) maps about 1.4 billion buildings, many with a height. You don't need the whole planet: take the one tile under your city, keep the buildings inside your box, and ask questions in SQL. One DuckDB file does it, here for Porto.

**You'll use:** the `data` profile (DuckDB with its spatial extension ready, polars, geopandas).

> Based on Mark Litwintschik's [Microsoft's Global Building Footprints (November 2026)](https://tech.marksblogg.com/ms-buildings-2026-11.html), which takes all 1.4 billion buildings into GeoParquet. This is the same idea, cut down to one city.

## 1. Make the workbench

**n** → **data** → JupyterLab → name `buildings`. Build, **s**.

## 2. One tile, one city, one file

The dataset is split into tiles (level-9 quadkeys, about 60 km across at Porto's latitude). `ST_QuadKey` says which tile a point is in, the dataset's list says where that tile is, and DuckDB reads it straight from the web. Save this as `porto.sql` in the workspace:

```sql
INSTALL httpfs;                     -- once: lets DuckDB read https:// URLs
LOAD spatial;

SET VARIABLE tiles = (
  SELECT list(Url)
  FROM read_csv('https://bfppub.blob.core.windows.net/%24web/2026-11-12/dataset-links.csv',
                types = {'QuadKey': 'VARCHAR'})
  WHERE QuadKey = ST_QuadKey(-8.61, 41.15, 9)        -- the tile under Porto
);

COPY (
  SELECT NULLIF(properties.height, -1)::DOUBLE       AS height,       -- -1 = unknown
         round(NULLIF(properties.confidence, -1), 2) AS confidence,
         ST_GeomFromGeoJSON(geometry)                AS geometry
  FROM read_json(getvariable('tiles'), format = 'newline_delimited')
  WHERE ST_Intersects(ST_GeomFromGeoJSON(geometry),
                      ST_MakeEnvelope(-8.70, 41.13, -8.55, 41.19))   -- Porto
  ORDER BY ST_Hilbert(ST_Centroid(ST_GeomFromGeoJSON(geometry)))   -- neighbours stay together
) TO 'porto.parquet' (FORMAT parquet, COMPRESSION zstd);
```

Run it from the workbench's shell (**h**):

```bash
duckdb -c ".read porto.sql"
```

Or from a notebook (also the way on Windows, where conda-forge has no DuckDB command line): `import duckdb; duckdb.sql(open("porto.sql").read())`.

About half a minute: a 39 MB download that becomes a 3.6 MB GeoParquet file of 30,678 buildings. Sorting along a Hilbert curve keeps nearby buildings in the same part of the file, so reading one area later is quick.

> [!TIP]
> Another city: change the point in `ST_QuadKey` and the box. A city on the edge of a tile needs two: `WHERE QuadKey IN (ST_QuadKey(…), ST_QuadKey(…))`.

## 3. Ask it things

```sql
LOAD spatial;
SET geometry_always_xy = true;      -- coordinates are lon, lat

SELECT count(*)                                         AS buildings,
       count(height)                                    AS with_height,
       round(avg(height), 1)                            AS avg_height_m,
       round(sum(ST_Area_Spheroid(geometry)) / 1e6, 1)  AS footprint_km2
FROM 'porto.parquet';
```

```
┌───────────┬─────────────┬──────────────┬───────────────┐
│ buildings │ with_height │ avg_height_m │ footprint_km2 │
├───────────┼─────────────┼──────────────┼───────────────┤
│     30678 │       30678 │          4.9 │          16.1 │
└───────────┴─────────────┴──────────────┴───────────────┘
```

The five biggest footprints:

```sql
SELECT round(ST_Area_Spheroid(geometry)) AS m2, round(height, 1) AS height,
       round(ST_X(ST_Centroid(geometry)), 4) AS lon, round(ST_Y(ST_Centroid(geometry)), 4) AS lat
FROM 'porto.parquet' ORDER BY m2 DESC LIMIT 5;
```

`geometry_always_xy` matters: without it DuckDB 2.0 stops and asks, because spheroid areas depend on which number is the latitude.

## 4. See it

In a notebook:

```python
import geopandas as gpd

porto = gpd.read_parquet("porto.parquet")
baixa = porto.cx[-8.62:-8.60, 41.14:41.15]          # a few streets downtown
baixa.explore(column="height", cmap="viridis", tiles="CartoDB positron")
```

GDAL reads the file too (`ogrinfo -so -al porto.parquet`), so QGIS and anything else built on it can open it.

## Know what you're looking at

Footprints come from a model looking at imagery, so check before you trust them. Mark's article found missed buildings, footprints over water and car parks, and dense blocks merged into one polygon (the likely reason Porto's count looks low). Some countries aren't covered at all. Heights are estimates.
