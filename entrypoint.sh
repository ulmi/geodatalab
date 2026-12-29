#!/bin/sh
# Container startup — the front end is chosen by GDL_FRONTEND:
#   jupyterlab (default)  start JupyterLab
#   marimo                start marimo (reactive notebooks) in edit mode
#   none                  sleep infinity — shell / VS Code Dev Containers only
# Older values still work: GDL_MODE=lab|server (= jupyterlab), idle (= none).
#
# Layout (identical on every geodatalab backend):
#   $GDL_ROOT/workspace     workspace (read-write)
#   $GDL_ROOT/data/<name>   data folders declared in geodatalab.toml (pixi run gdl)
# GDL_OPEN (optional) is the folder, relative to GDL_ROOT, the front end opens in.

ROOT="${GDL_ROOT:-/gdl}"
FRONTEND="${GDL_FRONTEND:-${GDL_MODE:-jupyterlab}}"
OPEN="$ROOT"
if [ -n "${GDL_OPEN:-}" ]; then
    if [ -d "${ROOT}/${GDL_OPEN}" ]; then
        OPEN="${ROOT}/${GDL_OPEN}"
    else
        echo "[geodatalab] GDL_OPEN=${GDL_OPEN} not found under ${ROOT} — ignoring" >&2
    fi
fi

case "$FRONTEND" in
  jupyterlab|lab|server)
    set -- --ip=0.0.0.0 --port=8888 --no-browser --allow-root "--ServerApp.root_dir=${ROOT}"
    [ "$OPEN" != "$ROOT" ] && set -- "$@" "--ContentsManager.preferred_dir=${GDL_OPEN}"
    exec jupyter lab "$@" ;;
  marimo)
    # The manager reads the token from this log line (same as Jupyter's "token=...").
    TOKEN="${JUPYTER_TOKEN:-$(python3 -c 'import secrets; print(secrets.token_hex(24))')}"
    echo "[geodatalab] marimo: http://localhost:8888/?access_token=${TOKEN}"
    cd "$OPEN" && exec marimo edit --headless --host 0.0.0.0 --port 8888 \
        --token --token-password "$TOKEN" --skip-update-check ;;
  *)
    # PID 1 gets no default signal handlers: a bare `sleep` would ignore the stop's SIGTERM
    # (10 s wait, then a kill). sh waiting on it exits at once.
    trap 'exit 0' TERM INT
    sleep infinity &
    wait $! ;;
esac
