# geodatalab on a remote machine

The data is 4 TB on a server at work, or you rent a big box for a week. Run geodatalab **there**, and use it from your laptop: Jupyter or marimo in your browser, or notebooks in VSCodium with the kernel on the server.

**You'll use:** ssh with port forwarding · `GDL_BIND` (optional) · the Jupyter extension in VSCodium (optional).

```
 laptop                        server
 browser, VSCodium ──ssh──▶  localhost:8888  JupyterLab "forest"
 QGIS              ──ssh──▶  localhost:5432  PostGIS "gisdb"
```

Workbenches listen on `127.0.0.1` of the server only, so nothing is open to the network. ssh carries everything, encrypted, with the login you already have.

## 1. Install on the server

```bash
ssh box
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
exec $SHELL -l        # reload the shell so it finds gdl (or log in again)
gdl
```

The manager is a terminal app, so it works over ssh like it does locally: **n** makes a workbench, **s** starts it. Run it inside `tmux` or `screen` if you want to come back to a long build after the connection drops.

> [!TIP]
> Workbenches keep running when you quit the manager and when you log out. If your server kills a user's processes at logout (systemd's `KillUserProcesses`), allow them once with `loginctl enable-linger $USER`.

## 2. Start it and get the address

From the TUI (**s**, and Overview shows the URL), or from the laptop without logging in:

```bash
ssh box '~/.local/bin/gdl -w forest start'
ssh box '~/.local/bin/gdl -w forest url'
# http://localhost:8888/lab?token=3f1c…
```

The same works for marimo; its address ends in `/?access_token=…`.

## 3. Open the tunnel

```bash
ssh -N -L 8888:localhost:8888 box
```

Leave it running and open the URL from step 2 in your laptop's browser. `localhost:8888` on the laptop now *is* the server's Jupyter.

To make it permanent, put the forwards in `~/.ssh/config` on the laptop, one line per workbench (the port is in the list and on Overview):

```
Host box
    HostName box.example.org
    User me
    LocalForward 8888 localhost:8888    # forest (JupyterLab)
    LocalForward 8890 localhost:8890    # roads (marimo)
    LocalForward 5432 localhost:5432    # gisdb (PostGIS)
```

Then `ssh -N box` opens them all. If a port is already taken on the laptop, use another on the left: `LocalForward 9888 localhost:8888`.

## 4. Notebooks in VSCodium, kernel on the server

Edit notebooks in VSCodium on the laptop while the code runs on the server, next to the data.

1. Install the **Jupyter** extension (`ms-toolsai.jupyter`, on Open VSX).
2. Keep the tunnel from step 3 open.
3. Open or create a `.ipynb`, then **Select Kernel → Select Another Kernel… → Existing Jupyter Server…** and paste the URL from step 2 (`http://localhost:8888/?token=…` is enough).
4. Pick the kernel (Python 3, or R in `forestry`).

The kernel runs in the server's workspace, so paths in your code are the **server's**: read data through `os.environ["GDL_DATA_LIDAR"]`, write results to the workspace. The notebook file itself stays on the laptop.

> [!TIP]
> Start the workbench with a fixed token so VSCodium remembers the server across restarts:
> `ssh box 'JUPYTER_TOKEN=pick-a-long-secret ~/.local/bin/gdl -w forest start'`

### The whole project on the server

To keep the notebooks on the server too, open the folder remotely with the **Open Remote - SSH** extension (`jeanp413.open-remote-ssh` on Open VSX; Microsoft's Remote-SSH doesn't run in VSCodium). Open the workbench's workspace on the server, then either:

- **Existing Jupyter Server…** with `http://localhost:8888/?token=…` (the server's own localhost, no tunnel needed), or
- **Python Environments…** and point it at the workbench's Python: the `Env:` line on Overview, plus `/bin/python`.

## 5. PostGIS and QGIS on the laptop

With `LocalForward 5432 localhost:5432`, the laptop's QGIS connects to `localhost:5432` with the user, database and password from the server's `geodatalab.toml`. Workbenches on the server reach it through `GDL_SERVICE_GISDB` as always.

## Without a tunnel

On a network you trust (a home LAN, a Tailscale or WireGuard network), start the workbench on an address the laptop can reach:

```bash
GDL_BIND=100.101.102.103 gdl -w forest start    # the server's Tailscale address
```

The URL gdl prints still says `localhost`: use the server's address instead. It's still behind its token, but plain HTTP: never bind `0.0.0.0` on a machine facing the internet.

## A coding agent on the laptop, gdl on the server

Every `--json` command works through ssh, so an agent on your laptop can drive the server:

```bash
ssh box '~/.local/bin/gdl -w forest exec --json --timeout 600 -- python chm.py'
```

See [Work with a coding agent](agent.md).
