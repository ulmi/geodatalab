# Get started

Installing takes one line and about two minutes. You don't need to be an administrator or to install anything else first.

## 1. Install

Open a terminal, paste the line for your system, and press Enter.

<!-- tabs:start -->

#### **Linux**

**Open a terminal:** look for *Terminal* in your app menu (or press Ctrl+Alt+T).

```bash
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
```

#### **macOS**

**Open a terminal:** press Cmd+Space, type `Terminal`, press Enter.

```bash
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
```

#### **Windows**

**Open a terminal:** press the Windows key, type `PowerShell`, press Enter.

```powershell
irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
```

<!-- tabs:end -->

> [!WARNING]
> **"_pasting a script from the internet into a terminal...hmmmm!!_"** Yeah, but you can check it first (it changes nothing outside your home folder), download it, read it and see what it does: [install.sh](https://github.com/ulmi/geodatalab/blob/main/install.sh) (Linux and macOS) or [install.ps1](https://github.com/ulmi/geodatalab/blob/main/install.ps1) (Windows). Or skip the script and [install by hand](#install-by-hand).

> [!NOTE]
> The installer is tested on Linux. It hasn't been run on a real Mac or Windows machine yet: if it fails there, [install by hand](#install-by-hand).

It tells you what it's doing, step by step, and ends with **GeoDataLab is installed.**

```
Installing GeoDataLab into /home/me/geodatalab

(1/4) pixi, the package manager geodatalab runs on
   done: pixi 0.87.0
(2/4) getting geodatalab
(3/4) installing the manager (a minute or two the first time)
   ready
(4/4) adding the gdl command and the GeoDataLab app
   app: GeoDataLab in your app menu

GeoDataLab is installed.
```

## Install by hand

The classic way, and what the script does for you. Works the same everywhere:

<!-- tabs:start -->

#### **Linux / macOS**

```bash
curl -fsSL https://pixi.sh/install.sh | sh       # pixi (from pixi.sh), then open a new terminal
git clone https://github.com/ulmi/geodatalab.git
cd geodatalab
pixi run gdl                                     # opens the manager
```

#### **Windows**

```powershell
irm -useb https://pixi.sh/install.ps1 | iex      # pixi (from pixi.sh), then open a new terminal
git clone https://github.com/ulmi/geodatalab.git
cd geodatalab
pixi run gdl                                     # opens the manager
```

<!-- tabs:end -->

Installed this way, run commands from the `geodatalab` folder as `pixi run gdl …` (these docs write just `gdl …`, which is what the installer adds). Want the app menu entry and the `gdl` command later? Run the installer with `GDL_DIR=/path/to/geodatalab`: it finds your checkout and only adds what's missing.

pixi's own installer is a script too. If you'd rather not run it either, pixi comes as a package (`brew install pixi`, `winget install prefix-dev.pixi`, and others) or a single file to download: see [pixi's install page](https://pixi.sh/latest/installation/).

> [!TIP]
> Cloned it onto a drive mounted `noexec` (some data disks are)? Programs can't run from there, and pixi keeps its environments inside the checkout. Send them to pixi's cache folder before the first run with `pixi config set --local detached-environments true`. The installer does this for you.

## 2. Open it

- **Linux:** *GeoDataLab* in your app menu.
- **macOS:** *GeoDataLab* in your Applications folder (in your home folder).
- **Windows:** *GeoDataLab* in the Start menu.


Or type `gdl` in a new terminal. Either way the manager opens in a terminal window: that's how it looks, on purpose (it works over ssh too).

## 3. Make your first workbench

The manager starts empty. Press **n** (or click **+ New**) and the wizard asks three things:

1. **What do you want?** A profile to work with data, a GUI app like QGIS, a service like PostGIS, or an environment someone sent you as a recipe file. The panel on the right says what's in it, whether it runs on your computer and roughly how much disk it takes.
2. **How should it run?** Keep the suggestions if you're not sure: pixi, JupyterLab, and `~/geodatalab-work` as the folder for your work (or point it at a project you already have).
3. **A name.** It suggests one. *Build it now* is ticked, so it starts installing straight away.

![Creating a forestry workbench: pick what you want, how it runs, a name](images/new-workbench.gif)

When it's built, press **s** to start it and **o** to open JupyterLab in your browser.

Next: [the use cases](use-cases/README.md) show whole workflows; [the manager](guide/manager.md) explains every tab.

## Updating and uninstalling

**Update:** inside the manager, *GDL Tools → Check for updates*. Or run the install line again: it updates instead of installing twice.

**Uninstall:** quit the manager, close QGIS and GRASS, then paste this. It says what it will remove and asks before doing it.

<!-- tabs:start -->

#### **Linux / macOS**

```bash
curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh \
  | sh -s -- --uninstall
```

#### **Windows**

```powershell
$env:GDL_UNINSTALL=1
irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
```

<!-- tabs:end -->

| It removes | It keeps |
|---|---|
| geodatalab and its settings | your workspace and data folders |
| every workbench: environment, container image, snapshots | database folders you chose |
| PostGIS databases kept in a container volume (the default) | pixi, since other programs may use it (delete `~/.pixi` if you don't want it) |
| the `gdl` command, the app and the PATH line | |

If it finds files of yours inside geodatalab's own folder, it stops and tells you which ones to move first. If it says the manager doesn't start, run the install line again and then uninstall, so your workbenches are removed properly.

It removes the copy that the `gdl` command runs, even if you installed it somewhere other than `~/geodatalab`. To skip the question (in a script, say), set `GDL_YES=1`.

Installed by hand? Delete your workbenches in the manager (**d**), then the folder you cloned.

> [!NOTE]
> Uninstalling is tested on Linux only, like the installer: not on macOS or Windows yet.

The installer's options: `GDL_DIR` (where geodatalab goes), `GDL_BIN_DIR` (where `gdl` goes), `GDL_NO_MENU=1`, `GDL_NO_PATH_UPDATE=1`, `GDL_REPO` (a fork), `GDL_YES=1` (uninstall without asking).
