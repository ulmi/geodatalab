#!/bin/sh
# geodatalab installer for Linux and macOS.
#
#     curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh
#
# What it does, and nothing else (no administrator rights, everything in your home folder):
#   1. installs pixi (https://pixi.sh) if you don't have it, with pixi's own installer;
#   2. gets geodatalab into ~/geodatalab (a git clone, so it can update itself; if you have no git,
#      pixi installs one for you); if it is already there, it updates it instead;
#   3. installs the manager's environment (on a drive that can't run programs, pixi's cache is used);
#   4. adds a `gdl` command (~/.local/bin/gdl) and a "GeoDataLab" app in your app menu (Linux) or
#      ~/Applications (macOS).
#
# Run it again any time: it updates instead of installing twice.
#
# Uninstall (asks first; your workspace and data folders are never touched):
#     curl -fsSL https://raw.githubusercontent.com/ulmi/geodatalab/main/install.sh | sh -s -- --uninstall
#
# Settings (all optional):
#   GDL_DIR=/path        where geodatalab goes (default ~/geodatalab)
#   GDL_BIN_DIR=/path    where the gdl command goes (default ~/.local/bin)
#   GDL_REPO=url|path    what to clone (default https://github.com/ulmi/geodatalab.git)
#   GDL_NO_MENU=1        no app menu entry
#   GDL_NO_PATH_UPDATE=1 don't add the gdl folder to your shell's PATH
#   GDL_YES=1            uninstall without asking
set -eu

REPO="${GDL_REPO:-https://github.com/ulmi/geodatalab.git}"
DIR="${GDL_DIR:-$HOME/geodatalab}"
BIN_DIR="${GDL_BIN_DIR:-$HOME/.local/bin}"
PIXI_BIN="$HOME/.pixi/bin"

if [ -t 1 ]; then B=$(printf '\033[1m'); G=$(printf '\033[32m'); Y=$(printf '\033[33m'); R=$(printf '\033[0m')
else B=""; G=""; Y=""; R=""; fi
step() { printf '\n%s%s%s %s\n' "$B" "$1" "$R" "$2"; }
note() { printf '   %s\n' "$*"; }
die()  { printf '\n%sgeodatalab installer: %s%s\n' "$Y" "$*" "$R" >&2; exit 1; }

case "$(uname -s)" in
  Linux) OS=linux ;;
  Darwin) OS=mac ;;
  *) die "this installer is for Linux and macOS. On Windows use install.ps1 (see the docs)." ;;
esac

# ── uninstall ─────────────────────────────────────────────────────────────────
if [ "${1:-}" = "--uninstall" ]; then
  PIXI=$(command -v pixi 2>/dev/null || true)
  [ -z "$PIXI" ] && [ -x "$PIXI_BIN/pixi" ] && PIXI="$PIXI_BIN/pixi"
  apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  # the copy the gdl command runs, unless GDL_DIR says otherwise: never some other checkout
  if [ -z "${GDL_DIR:-}" ] && grep -qs "Made by install.sh" "$BIN_DIR/gdl"; then
    DIR=$(sed -n 's|.*--manifest-path "\(.*\)/pixi.toml".*|\1|p' "$BIN_DIR/gdl")
    [ -n "$DIR" ] || die "can't tell where geodatalab is from $BIN_DIR/gdl. Say it with GDL_DIR=..."
  fi

  # every check comes before the question, and nothing is removed until all of them pass
  manager=""
  if [ -d "$DIR" ]; then
    { [ -f "$DIR/pixi.toml" ] && [ -d "$DIR/gdl" ]; } || die "$DIR doesn't look like geodatalab: not deleting it."
    GIT=$(command -v git 2>/dev/null || echo "$PIXI_BIN/git")
    [ -d "$DIR/.git" ] || die "$DIR isn't a copy this installer made: delete it by hand."
    files=$("$GIT" -C "$DIR" status --porcelain 2>/dev/null) || die "couldn't check $DIR for files of yours: not deleting it."
    yours=$(printf '%s\n' "$files" | sed -n 's/^?? /     /p')
    [ -z "$yours" ] || die "these files in $DIR aren't geodatalab's. Move them out first:
$yours"
    if [ -n "$PIXI" ] && (cd "$DIR" && PYTHONPATH="$DIR" "$PIXI" run --as-is --manifest-path "$DIR/pixi.toml" \
         -e default python -c "from gdl.cleanup import uninstall_main") >/dev/null 2>&1; then
      manager=1
    elif [ -f "$DIR/geodatalab.toml" ]; then
      die "the manager doesn't start, so its workbenches can't be removed safely. Run the installer again, then uninstall."
    fi
  fi

  printf '%sUninstalling GeoDataLab%s\n\n' "$B" "$R"
  note "This removes:"
  [ -d "$DIR" ] && note "  $DIR (geodatalab and its settings)"
  note "  every workbench's environment, container image and service database volume"
  [ -f "$BIN_DIR/gdl" ] && note "  $BIN_DIR/gdl"
  [ -f "$apps/geodatalab.desktop" ] && note "  the GeoDataLab app ($apps/geodatalab.desktop)"
  [ -f "$HOME/Applications/GeoDataLab.command" ] && note "  the GeoDataLab app (~/Applications/GeoDataLab.command)"
  note "  the PATH line the installer added to your shell"
  note "It keeps: your workspace and data folders, database folders you chose, pixi (~/.pixi)."
  if [ -z "${GDL_YES:-}" ]; then
    [ -r /dev/tty ] || die "can't ask for confirmation here. Run it again with GDL_YES=1 to go ahead."
    printf '\n   Remove GeoDataLab? [y/N] '
    read -r answer < /dev/tty || answer=""
    case "$answer" in y|Y|yes|YES) ;; *) note "Nothing removed."; exit 0 ;; esac
  fi

  step "(1/2)" "workbenches: stopping them, removing their environments, images and volumes"
  if [ -n "$manager" ]; then
    (cd "$DIR" && PYTHONPATH="$DIR" "$PIXI" run --as-is --manifest-path "$DIR/pixi.toml" -e default \
      python -c "from gdl.cleanup import uninstall_main; uninstall_main()") \
      || die "stopped before removing anything else (see above)."
  else
    note "none"
  fi

  step "(2/2)" "geodatalab, the gdl command, the app and the PATH line"
  if [ -d "$DIR" ]; then
    rm -rf "$DIR" && note "removed $DIR"
  fi
  if [ -f "$BIN_DIR/gdl" ] && grep -q "Made by install.sh" "$BIN_DIR/gdl"; then rm -f "$BIN_DIR/gdl" && note "removed $BIN_DIR/gdl"; fi
  [ -f "$apps/geodatalab.desktop" ] && rm -f "$apps/geodatalab.desktop" && note "removed the app menu entry"
  [ -f "$HOME/Applications/GeoDataLab.command" ] && rm -f "$HOME/Applications/GeoDataLab.command" && note "removed ~/Applications/GeoDataLab.command"
  for rc in "$HOME/.zshrc" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.profile" "$HOME/.config/fish/config.fish"; do
    if [ -f "$rc" ] && grep -q '# geodatalab$' "$rc"; then
      grep -v '# geodatalab$' "$rc" > "$rc.gdl-tmp" && cat "$rc.gdl-tmp" > "$rc" && rm -f "$rc.gdl-tmp"
      note "removed the PATH line from $rc"
    fi
  done
  printf '\n%sGeoDataLab is uninstalled.%s\n' "$G$B" "$R"
  note "pixi stays (other programs may use it). To remove it too: rm -rf ~/.pixi"
  exit 0
fi

command -v curl >/dev/null 2>&1 || die "it needs curl. Install curl with your system's package manager and try again."

printf '%sInstalling GeoDataLab%s into %s\n' "$B" "$R" "$DIR"

# 1. pixi ──────────────────────────────────────────────────────────────────────
step "(1/4)" "pixi, the package manager geodatalab runs on"
PIXI=$(command -v pixi 2>/dev/null || true)
[ -z "$PIXI" ] && [ -x "$PIXI_BIN/pixi" ] && PIXI="$PIXI_BIN/pixi"
if [ -n "$PIXI" ]; then
  note "already there: $("$PIXI" --version 2>/dev/null || echo pixi)"
else
  note "installing it (a single program in ~/.pixi) ..."
  curl -fsSL https://pixi.sh/install.sh | sh >/dev/null || die "pixi didn't install. Check your internet connection and try again."
  PIXI="$PIXI_BIN/pixi"
  [ -x "$PIXI" ] || die "pixi didn't install (no $PIXI)."
  note "done: $("$PIXI" --version)"
fi
export PATH="$PIXI_BIN:$PATH"

# git: the updater needs it; pixi brings one along when the system has none
GIT=$(command -v git 2>/dev/null || true)
if [ -z "$GIT" ]; then
  note "no git on this computer: pixi installs one for geodatalab ..."
  "$PIXI" global install git >/dev/null 2>&1 || die "couldn't install git through pixi."
  GIT="$PIXI_BIN/git"
fi

# 2. geodatalab ────────────────────────────────────────────────────────────────
if [ -d "$DIR/.git" ]; then
  step "(2/4)" "updating geodatalab"
  if "$GIT" -C "$DIR" pull --ff-only --quiet 2>/dev/null; then note "up to date"
  else note "${Y}couldn't update it (files changed here?): keeping it as it is${R}"; fi
elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
  die "$DIR already exists and isn't a geodatalab folder. Move it away, or choose another place with GDL_DIR=..."
else
  step "(2/4)" "getting geodatalab"
  "$GIT" clone --quiet "$REPO" "$DIR" || die "couldn't download geodatalab. Check your internet connection and try again."
  note "in $DIR"
fi
[ -f "$DIR/pixi.toml" ] || die "$DIR has no pixi.toml: is GDL_REPO right?"

# 3. the manager's environment ─────────────────────────────────────────────────
step "(3/4)" "installing the manager (a minute or two the first time)"
if [ "$OS" = linux ] && command -v findmnt >/dev/null 2>&1 && \
   findmnt -no OPTIONS --target "$DIR" 2>/dev/null | tr ',' '\n' | grep -qx noexec; then
  note "this drive can't run programs: environments go to pixi's cache folder instead"
  (cd "$DIR" && "$PIXI" config set --local detached-environments true)
fi
"$PIXI" install --manifest-path "$DIR/pixi.toml" -e default --quiet >/dev/null 2>&1 \
  || "$PIXI" install --manifest-path "$DIR/pixi.toml" -e default \
  || die "the manager's environment didn't install (see the messages above)."
note "ready"

# 4. the gdl command and the app ───────────────────────────────────────────────
step "(4/4)" "adding the gdl command and the GeoDataLab app"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/gdl" <<EOF
#!/bin/sh
# geodatalab's manager. Made by install.sh; run the installer again to refresh it.
export PATH="$PIXI_BIN:\$PATH"
export PYTHONPATH="$DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PIXI" run --as-is --manifest-path "$DIR/pixi.toml" -e default python -m gdl "\$@"
EOF
chmod 755 "$BIN_DIR/gdl"
note "command: $BIN_DIR/gdl"

if [ -z "${GDL_NO_MENU:-}" ]; then
  if [ "$OS" = linux ]; then
    apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$apps"
    cat > "$apps/geodatalab.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=GeoDataLab
GenericName=Geospatial workbenches
Comment=Make and run geospatial workbenches: JupyterLab, marimo, QGIS, GRASS, PostGIS
Exec=$BIN_DIR/gdl
Icon=$DIR/images/logo_nobg.png
Terminal=true
Categories=Science;Geography;
Keywords=GIS;QGIS;GRASS;Jupyter;lidar;
EOF
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps" >/dev/null 2>&1 || true
    note "app: GeoDataLab in your app menu"
  else
    mkdir -p "$HOME/Applications"
    app="$HOME/Applications/GeoDataLab.command"
    printf '#!/bin/sh\nexec "%s"\n' "$BIN_DIR/gdl" > "$app"
    chmod 755 "$app"
    note "app: GeoDataLab in your Applications folder (double-click it)"
  fi
fi

# the gdl folder on PATH, for typing gdl in a terminal
case ":$PATH:" in
  *":$BIN_DIR:"*) on_path=1 ;;
  *) on_path="" ;;
esac
if [ -z "$on_path" ] && [ -z "${GDL_NO_PATH_UPDATE:-}" ]; then
  line="export PATH=\"$BIN_DIR:\$PATH\"   # geodatalab"
  case "$(basename "${SHELL:-sh}")" in
    zsh)  rc="$HOME/.zshrc" ;;
    bash) if [ "$OS" = mac ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi ;;
    fish) rc="$HOME/.config/fish/config.fish"; line="fish_add_path \"$BIN_DIR\"   # geodatalab" ;;
    *)    rc="$HOME/.profile" ;;
  esac
  if ! grep -qs '# geodatalab' "$rc"; then
    mkdir -p "$(dirname "$rc")"
    printf '\n%s\n' "$line" >> "$rc"
    note "added $BIN_DIR to your PATH in $rc (new terminals)"
  fi
fi

printf '\n%sGeoDataLab is installed.%s\n' "$G$B" "$R"
if [ -z "${GDL_NO_MENU:-}" ]; then
  if [ "$OS" = linux ]; then note "Open it: GeoDataLab in your app menu, or type  gdl  in a new terminal."
  else note "Open it: GeoDataLab in your Applications folder, or type  gdl  in a new terminal."; fi
else
  note "Open it: type  gdl  in a new terminal."
fi
note "Update it later from inside (GDL Tools), or run this installer again."
