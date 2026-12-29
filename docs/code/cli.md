# Command line

Anything the manager does, the terminal can do. `-w NAME` picks the workbench; leave it out and you get `default`, or the only one there is.

```bash
gdl start | stop | restart | status | url | open | logs | shell
gdl build [--profile lab] [--no-cache]     # build the env or image
gdl lock                                   # this workbench to the latest versions (only this one)
gdl -w pinhel update                   # re-lock, rebuild, restart

gdl -w pinhel packages --bundles=+db,-leafmap --extras="qgis pypi:viewinline"
gdl search geopand                     # find a conda-forge package
gdl -w pinhel snapshot --label "before update"
gdl -w pinhel history                  # every change; undo ID / restore ID go back
gdl -w pinhel rename pinhel-old        # or: duplicate NEW
gdl export ~/pinhel.gdlenv.toml
gdl import ~/pinhel.gdlenv.toml --name pinhel --workspace ~/work --data ccdrn=/media/disk/CCDRN
gdl -w qgis app                        # open a GUI app; menu [--remove] for the app menu
gdl self-update [--check]              # update geodatalab itself
```

**Run your own scripts inside a workbench** with `exec`: it starts in the workspace with every `GDL_*` variable set, like the shell. Reach the data folders through their variables, `$GDL_DATA_<NAME>` or `$GDL_DATA/<name>` (a relative `data/<name>` doesn't work from the workspace). Input goes in, output comes out, and the exit code is the command's, so scripts, cron and CI can rely on it. A container workbench has to be running; for a service it runs in the service's container.

```bash
gdl -w pinhel exec -- python make_tiles.py --bbox 1,2,3,4
gdl -w pinhel exec -- bash -c 'gdalinfo "$GDL_DATA_CCDRN/dem.tif"'
gdl -w pinhel exec -- bash -s < clip.sh    # a script that lives outside the workbench
gdl -w gisdb exec -- psql -U gis -d gis -c 'select postgis_full_version()'
```

For scripts and agents that want data instead of text, see [Scripts and agents](../code/agents.md).
