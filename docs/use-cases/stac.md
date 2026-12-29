# Satellite imagery from STAC

Find Sentinel-2 scenes for an area and a season, load only the bands and pixels you need, and compute an index, without downloading whole scenes.

**You'll use:** the `remote-sensing` profile (STAC, odc-stac, spyndex, Earth Engine).

## 1. Make the workbench

**n** → **remote-sensing** → JupyterLab → name `rs`. Build, **s**, **o**.

## 2. Search a catalogue

```python
from pystac_client import Client

cat = Client.open("https://earth-search.aws.element84.com/v1")
items = cat.search(collections=["sentinel-2-l2a"],
                   bbox=[-7.95, 40.45, -7.75, 40.60],
                   datetime="2026-06-01/2026-08-31",
                   query={"eo:cloud_cover": {"lt": 10}}).item_collection()
len(items)
```

## 3. Load just your area

```python
import odc.stac
ds = odc.stac.load(items, bands=["red", "nir"], bbox=[-7.95, 40.45, -7.75, 40.60],
                   resolution=10, groupby="solar_day", chunks={})
```

`chunks={}` keeps it lazy: pixels are read when you compute.

## 4. An index, the median of the summer

```python
import spyndex
ndvi = spyndex.computeIndex("NDVI", params={"N": ds.nir, "R": ds.red})
ndvi.median("time").compute().rio.to_raster("ndvi_summer.tif")
```

spyndex knows over 200 indices by name (NDWI, EVI, NBR, …).

## Earth Engine

`earthengine-api` and `geemap` are in the profile. Authenticate once from the workbench's shell (**h**): `earthengine authenticate`.
