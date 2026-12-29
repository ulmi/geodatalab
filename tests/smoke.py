#!/usr/bin/env python3
"""geodatalab smoke test — run inside the workbench (any backend).

    python tests/smoke.py [profile]          # pixi / host
    python /opt/geodatalab/smoke.py          # container (pixi run shell)

Profile defaults to $GDL_PROFILE. Imports every package the profile promises
and runs one tiny operation for the important ones. Exit code 1 on failure.
"""
from __future__ import annotations

import importlib
import os
import sys
import time
import tomllib
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

profile = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GDL_PROFILE", "lab")
backend = os.environ.get("GDL_BACKEND", "container")

# What each profile promises: the `check` lists of its bundles in profiles.toml
# (next to this file in the image, requirements/ in the repo).
here = Path(__file__).resolve().parent
src = next((p for p in (here / "profiles.toml", here.parent / "requirements" / "profiles.toml") if p.exists()), None)
if src is None:
    sys.exit("profiles.toml not found")
data = tomllib.loads(src.read_text(encoding="utf-8"))
if profile not in data.get("profile", {}):
    sys.exit(f"unknown profile {profile!r}")

modules: list[str] = []
expected_missing: dict[str, str] = {}
for name in data["profile"][profile]["bundles"]:
    bundle = data["bundle"][name]
    for mod in bundle.get("check", []):
        if backend != "container" and bundle.get("pixi_missing"):
            expected_missing[mod] = bundle["pixi_missing"]
        elif mod not in modules:
            modules.append(mod)
r_packages: list[str] = []
for name in data["profile"][profile]["bundles"]:
    r_packages += [p for p in data["bundle"][name].get("check_r", []) if p not in r_packages]
julia_packages: list[str] = []  # check_julia: `using <pkg>` in julia
for name in data["profile"][profile]["bundles"]:
    julia_packages += [p for p in data["bundle"][name].get("check_julia", []) if p not in julia_packages]
cli_tools: list[str] = []      # check_cli: commands that must run (`<tool> --version`)
duckdb_ext: list[str] = []     # duckdb: extensions installed at build, LOADed offline here
for name in data["profile"][profile]["bundles"]:
    cli_tools += [t for t in data["bundle"][name].get("check_cli", []) if t not in cli_tools]
    duckdb_ext += [e.split()[0] for e in data["bundle"][name].get("duckdb", []) if e.split()[0] not in duckdb_ext]
if backend == "container":
    modules.append("pylasr")  # requirements/build.txt + lasR, in every image
else:
    expected_missing["pylasr"] = "lasR not packaged for conda-forge"

# ── functional checks ─────────────────────────────────────────────────────────

def chk_geopandas():
    import geopandas as gpd
    from shapely.geometry import Point
    g = gpd.GeoSeries([Point(-8.6, 41.1)], crs=4326).to_crs(3763).buffer(100)
    assert 31_000 < g.area.iloc[0] < 32_000

def chk_rasterio():
    import numpy as np, rasterio
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin
    with MemoryFile() as mf:
        with mf.open(driver="GTiff", width=4, height=4, count=1, dtype="float32",
                     crs="EPSG:3763", transform=from_origin(0, 4, 1, 1)) as ds:
            ds.write(np.ones((1, 4, 4), "float32"))
        with mf.open() as ds:
            assert ds.read(1).sum() == 16
    return f"{rasterio.__version__} (GDAL {rasterio.__gdal_version__})"

def chk_sklearn():
    import numpy as np
    from sklearn.cluster import KMeans
    x = np.r_[np.zeros((10, 2)), np.ones((10, 2)) * 5]
    assert len(set(KMeans(2, n_init=3, random_state=0).fit_predict(x))) == 2

def chk_skimage():
    import numpy as np
    from skimage import filters
    assert filters.gaussian(np.eye(8), sigma=1).shape == (8, 8)

def chk_xrspatial():
    import numpy as np, xarray as xr
    from xrspatial import slope
    dem = xr.DataArray(np.add.outer(np.arange(10.0), np.arange(10.0)),
                       dims=("y", "x"), coords={"y": np.arange(10.0), "x": np.arange(10.0)})
    assert float(slope(dem)[5, 5]) > 0

def chk_esda():
    import numpy as np
    from libpysal.weights import lat2W
    from esda.moran import Moran
    w = lat2W(5, 5)
    m = Moran(np.arange(25.0), w, permutations=0)
    assert m.I > 0.5

def chk_duckdb():
    import duckdb
    # duckdb 2.0: relations no longer have fetchone() — use fetchall()/execute()
    assert duckdb.sql("select 41 + 1").fetchall()[0][0] == 42
    return duckdb.__version__

def chk_pdal():
    import pdal
    import json
    p = pdal.Pipeline(json.dumps({"pipeline": [
        {"type": "readers.faux", "mode": "constant", "count": 10,
         "bounds": "([0, 1], [0, 1], [0, 1])"},
        {"type": "filters.stats"},
    ]}))
    assert p.execute() == 10
    return pdal.__version__

def chk_saga():
    from PySAGA import saga_api as s
    if hasattr(s, "SG_Initialize_Environment"):  # SAGA 9.8 (Debian); gone by 9.14 (conda)
        s.SG_Initialize_Environment(True, True)
    else:
        s.SG_Get_Tool_Library_Manager().Add_Default_Libraries()
    n = s.SG_Get_Tool_Library_Manager().Get_Count()
    assert n > 0, "no SAGA tool libraries loaded"
    return f"{s.SAGA_API_Get_Version().split()[-1]}, {n} libs"

def chk_grass():
    import grass.script  # noqa: F401
    import shutil, subprocess
    exe = shutil.which("grass")
    return subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.split("\n")[0] if exe else "no grass exe"

def chk_netcdf4():
    import netCDF4, numpy as np
    with netCDF4.Dataset("smoke.nc", "w", diskless=True, persist=False) as ds:  # in memory, through HDF5
        ds.createDimension("t", 3)
        ds.createVariable("v", "f4", ("t",), zlib=True)[:] = np.arange(3)
        assert ds["v"][:].sum() == 3
    return f"{netCDF4.__version__}, HDF5 {netCDF4.__hdf5libversion__}"

def chk_h5py():
    import h5py, numpy as np
    with h5py.File("smoke.h5", "w", driver="core", backing_store=False) as f:
        f.create_dataset("v", data=np.arange(3), compression="gzip")
        assert f["v"][:].sum() == 3
    return f"{h5py.__version__}, HDF5 {h5py.version.hdf5_version}"

def chk_laspy():
    import io, laspy, numpy as np
    las = laspy.create(point_format=3, file_version="1.4")
    las.x, las.y, las.z = np.array([1.0, 2.0]), np.array([3.0, 4.0]), np.array([5.0, 6.0])
    buf = io.BytesIO()
    las.write(buf, do_compress=True, laz_backend=laspy.LazBackend.Lazrs)  # LAZ through lazrs
    buf.seek(0)
    assert laspy.read(buf).z.max() == 6.0
    return laspy.__version__

CHECKS = {
    "geopandas": chk_geopandas, "rasterio": chk_rasterio, "sklearn": chk_sklearn,
    "skimage": chk_skimage, "xrspatial": chk_xrspatial, "esda": chk_esda,
    "duckdb": chk_duckdb, "pdal": chk_pdal, "PySAGA.saga_api": chk_saga,
    "grass.script": chk_grass, "netCDF4": chk_netcdf4, "h5py": chk_h5py, "laspy": chk_laspy,
}

# ── run ───────────────────────────────────────────────────────────────────────

print(f"geodatalab smoke test — profile={profile} backend={backend} python={sys.version.split()[0]}\n")
failed = 0
for mod in modules:
    t0 = time.time()
    try:
        m = importlib.import_module(mod)
        detail = getattr(m, "__version__", "")
        if mod in CHECKS:
            extra = CHECKS[mod]()
            detail = extra or detail
        print(f"  ok    {mod:<22} {detail}  ({time.time() - t0:.1f}s)")
    except Exception as exc:  # noqa: BLE001
        failed += 1
        print(f"  FAIL  {mod:<22} {type(exc).__name__}: {exc}")

if r_packages:
    import shutil, subprocess
    rscript = shutil.which("Rscript")
    for pkg in r_packages:
        t0 = time.time()
        r = subprocess.run([rscript, "-e", f"suppressMessages(library({pkg})); cat(format(packageVersion('{pkg}')))"],
                           capture_output=True, text=True) if rscript else None
        if r and r.returncode == 0:
            print(f"  ok    R {pkg:<20} {r.stdout.strip()}  ({time.time() - t0:.1f}s)")
        else:
            failed += 1
            print(f"  FAIL  R {pkg:<20} {(r.stderr.strip().splitlines() or ['?'])[-1] if r else 'no Rscript'}")

if julia_packages:
    import shutil, subprocess
    julia = shutil.which("julia")
    for pkg in julia_packages:
        t0 = time.time()
        r = subprocess.run([julia, "--startup-file=no", "-e", f"using {pkg}; print(pkgversion({pkg}))"],
                           capture_output=True, text=True) if julia else None
        if r and r.returncode == 0:
            print(f"  ok    julia {pkg:<16} {r.stdout.strip()}  ({time.time() - t0:.1f}s)")
        else:
            failed += 1
            print(f"  FAIL  julia {pkg:<16} {(r.stderr.strip().splitlines() or ['?'])[-1] if r else 'no julia'}")

if cli_tools:
    import shutil, subprocess
    for tool in cli_tools:
        exe = shutil.which(tool)
        if not exe and backend == "pixi" and sys.platform == "win32":
            print(f"  skip  $ {tool:<20} expected on pixi/Windows: no conda-forge win-64 build")
            continue
        r = subprocess.run([exe, "--version"], capture_output=True, text=True) if exe else None
        if r and r.returncode == 0:
            print(f"  ok    $ {tool:<20} {(r.stdout.strip().splitlines() or [''])[0]}")
        else:
            failed += 1
            print(f"  FAIL  $ {tool:<20} {'not on PATH' if not exe else (r.stderr.strip() or 'exit ' + str(r.returncode))}")

if duckdb_ext:
    try:
        import duckdb
        con = duckdb.connect()
        con.execute("SET autoinstall_known_extensions = false")  # must already be on disk
    except Exception as exc:  # noqa: BLE001
        con, why = None, f"{type(exc).__name__}: {exc}"
    for e in duckdb_ext:
        try:
            if con is None:
                raise RuntimeError(why)
            con.execute(f"LOAD {e}")
            if e == "spatial":
                assert con.execute("SELECT ST_AsText(ST_Point(1, 2))").fetchall()[0][0] == "POINT (1 2)"
            print(f"  ok    duckdb {e:<15} loaded offline")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  duckdb {e:<15} {type(exc).__name__}: {str(exc).splitlines()[0]}")

for mod, why in expected_missing.items():
    print(f"  skip  {mod:<22} expected on {backend}: {why}")

print("\nworkbench layout:")
for var in ("GDL_ROOT", "GDL_WORKSPACE", "GDL_DATA"):
    val = os.environ.get(var)
    ok = val and os.path.isdir(val)
    print(f"  {'ok  ' if ok else 'warn'}  {var}={val}")
for var, val in sorted(os.environ.items()):
    if var.startswith("GDL_DATA_"):
        print(f"  {'ok  ' if os.path.isdir(val) else 'warn'}  {var}={val}"
              f"{'  (empty)' if os.path.isdir(val) and not os.listdir(val) else ''}")

total = len(modules) + len(r_packages) + len(julia_packages) + len(cli_tools) + len(duckdb_ext)
print(f"\n{'FAILED' if failed else 'PASSED'}: {total - failed}/{total} checks")
sys.exit(1 if failed else 0)
