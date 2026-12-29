# Road network analysis from OSM

Travel times to the nearest health centre, service areas, the shortest paths across a city. The road network comes from OpenStreetMap, read from a local `.pbf` file, so the analysis doesn't download anything at run time.

**You'll use:** the `urban` profile · marimo · a read-only data folder with the `.pbf`.

## 1. Get the extract once

Download your region from [Geofabrik](https://download.geofabrik.de) (or BBBike for a city), e.g. `portugal-latest.osm.pbf`, into a folder of yours.

## 2. Make the workbench

**n** → **urban** → front end **marimo** (notebooks that are plain `.py` files) → name `roads`. Then Settings → **Data folders**: name `osm`, the folder with the `.pbf`, **read-only**.

![Settings of the roads workbench](../images/shots/settings.webp)

## 3. Build the network

```python
import os, networkx as nx
from pyrosm import OSM

osm = OSM(os.path.join(os.environ["GDL_DATA_OSM"], "portugal-latest.osm.pbf"),
          bounding_box=[-8.70, 41.10, -8.55, 41.20])          # Porto
nodes, edges = osm.get_network(network_type="driving", nodes=True)
G = osm.to_graph(nodes, edges, graph_type="networkx")
```

## 4. Ask it things

```python
# travel time per edge, from length and the speed limit (50 km/h when missing)
speed = edges["maxspeed"].str.extract(r"(\d+)")[0].astype(float).fillna(50)
for (u, v, k, d), s in zip(G.edges(keys=True, data=True), speed):
    d["minutes"] = d["length"] / (s * 1000 / 60)

origin = nodes.loc[nodes.geometry.distance(clinic).idxmin(), "id"]
reach = nx.single_source_dijkstra_path_length(G, origin, cutoff=15, weight="minutes")
service_area = nodes[nodes["id"].isin(reach)]            # everything within 15 minutes
```

For big areas, [quackosm](https://github.com/kraina-ai/quackosm) reads `.pbf` files through DuckDB and is much lighter on memory; [pandana](https://udst.github.io/pandana/) does accessibility queries over many origins at once. Both come with `urban`.

## No network at all

Everything above reads local files, so it runs on a plane. `osmnx` is in the profile too, but it downloads from Overpass: use it when you're online, pyrosm or quackosm when you're not.
