# The settings file

![Settings of a workbench](../images/shots/settings.webp)

The manager writes `geodatalab.toml`, but it's yours to edit too (there's a `geodatalab.example.toml`; the real one isn't committed):

```toml
backend = "pixi"
profile = "lab"
port = 8888
workspace = "/home/me/projects"

[[data]]
name = "ccdrn"
path = "/media/disk1/CCDRN"
ro = true

[workbench.pinhel]     # another workbench or service: only what's different
port = 8890
profile = "kitchen"

[gdl]                 # the manager itself (GDL Settings)
runtime = "podman"    # "" = whatever it finds
theme = "nord"
```

| Variable | Effect |
|----------|--------|
| `JUPYTER_TOKEN` | Fixed Jupyter token (unset = a random one) |
| `GDL_WORKBENCH` | Same as `-w NAME` |
| `GDL_BACKEND` | Use another backend this once |
| `GDL_RUNTIME` | `podman` or `docker` this once |
| `GDL_BIND` | Listen address (default `127.0.0.1`; `0.0.0.0` opens it to the network, still behind the token) |
| `GDL_CONFIG` | Use another settings file |
