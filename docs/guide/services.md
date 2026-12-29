# Services: PostGIS and friends

The manager also runs ready-made service containers from `templates/`. **n**, pick one under *Run a service* (PostGIS, say), then the image (Debian or Alpine), the version ([PostgreSQL](https://www.postgresql.org) 15 to 19, PostGIS 3.7) and, if you like, a **database folder**. Then **s**.

![Step 2 of the wizard for PostGIS](../images/shots/wizard-postgis.webp)

Every workbench finds the service's address in `GDL_SERVICE_<NAME>`, already right for wherever it runs:

```python
import os
from sqlalchemy import create_engine
eng = create_engine(os.environ["GDL_SERVICE_GISDB"])
gdf.to_postgis("parcels", eng)            # psycopg2 + GeoAlchemy2 come with every GIS profile
```

**Database folder.** Leave it empty and the data lives in a container volume, gone when you delete the service. Give it a folder of yours and the database sits there instead, outside the container: delete the service, make a new one pointed at the same folder, and you're back, password and all. The wizard tells you what it finds in the folder, and if the database there is another PostgreSQL version it switches to the one that opens it. You don't have to reuse anything, though: an empty folder (or none) gives a fresh database. On Linux the files belong to the container's postgres user, so to remove the folder by hand use `podman unshare rm -rf <folder>` (Podman) or `sudo` (Docker).

**Versions.** Another PostGIS on the same PostgreSQL (3.6 → 3.7, say) is just a new image: change it in Settings → Image, restart, then run `SELECT postgis_extensions_upgrade();` in the shell (**h**). A new PostgreSQL major (17 → 18) can't open the old data; geodatalab refuses to start it rather than let it fail halfway. Make a new service with the new version and another folder, then carry the data over with `pg_dumpall` and `psql`.

Containers find each other by name on the `geodatalab` network. Ports are published on `127.0.0.1`, so pixi workbenches and QGIS use `localhost:<port>`. The password is generated for you. **h** opens `psql`, **u** pulls a newer image, and your own templates go in `templates.d/`.
