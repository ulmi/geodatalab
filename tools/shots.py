#!/usr/bin/env python3
"""Screenshots of the manager for the docs: drives the TUI headless and saves WebP images.

Runs against the settings gdl would use (geodatalab.toml of the checkout, or
GDL_CONFIG), so set up a demo checkout first: a copy in ~ with a few workbenches,
one of them built and running (the Monitor and History shots need it). From that
checkout:

    PYTHONPATH=. pixi run --as-is -e default python tools/shots.py OUT_DIR \\
        --running teaching --app qgis

Your home folder is written as /home/me and Jupyter tokens are hidden. Start the
running workbench with JUPYTER_TOKEN set to something fake too: behind a dialog the
URL wraps and a real token would show in pieces.

Textual saves SVG, but an SVG shown as an image can't load its font (Fira Code, from
a CDN), and the fallback font's widths break the box borders apart. So each SVG is
rendered once with the real font (rsvg-convert, cwebp from conda-forge via
`pixi exec`; Fira Code's TTF is fetched to ~/.cache/geodatalab-shots the first time)
into a lossless WebP, which every browser and GitHub show as it is.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

SIZE = (132, 40)


HEX = re.compile(r"(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{12,}")  # a token, or a piece of one


TEXT = re.compile(r"(<text\b[^>]*>)([^<]*)(</text>)")


def scrub(svg: str) -> str:
    """No user name, no token. A text run that gets shorter loses its fixed
    textLength, or the browser would stretch it to the old width."""
    def fix(m: re.Match) -> str:
        head, text, tail = m.groups()
        new = re.sub(r"(token=)[0-9a-f]{8,}", r"\1…", text.replace(str(Path.home()), "/home/me"))
        new = HEX.sub("…", new)
        if new != text:
            head = re.sub(r'\s+textLength="[^"]*"', "", head)
        return head + new + tail
    return TEXT.sub(fix, svg.replace(str(Path.home()), "/home/me") if "<text" not in svg else svg)


FIRA = "https://cdnjs.cloudflare.com/ajax/libs/firacode/6.2.0/ttf/FiraCode-{}.ttf"
CACHE = Path.home() / ".cache" / "geodatalab-shots"


def font_config() -> Path:
    """A fontconfig file that knows Fira Code (the font Textual's SVG asks for)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for w in ("Regular", "Bold"):
        ttf = CACHE / f"FiraCode-{w}.ttf"
        if not ttf.exists():
            urllib.request.urlretrieve(FIRA.format(w), ttf)
    conf = CACHE / "fonts.conf"
    conf.write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
                    f"<dir>{CACHE}</dir><include ignore_missing=\"yes\">/etc/fonts/fonts.conf</include>"
                    f"<cachedir>{CACHE / 'fc'}</cachedir></fontconfig>")
    return conf


def to_webp(svgs: list[Path], out: Path) -> list[Path]:
    """Render each SVG with Fira Code into OUT/<name>.webp (lossless). One pixi exec for all."""
    script = "set -e\n" + "".join(
        f'rsvg-convert "{s}" -o "{s.with_suffix(".png")}"\n'
        f'cwebp -quiet -lossless -z 9 "{s.with_suffix(".png")}" -o "{out / (s.stem + ".webp")}"\n' for s in svgs)
    env = {**os.environ, "FONTCONFIG_FILE": str(font_config())}
    subprocess.run(["pixi", "exec", "-s", "librsvg", "-s", "libwebp", "--", "sh", "-c", script], check=True, env=env)
    return [out / (s.stem + ".webp") for s in svgs]


async def shoot(out: Path, running: str, app_inst: str) -> list[Path]:
    from gdl.tui import GeodatalabApp

    made: list[Path] = []
    app = GeodatalabApp(running)
    async with app.run_test(size=SIZE) as pilot:
        async def pause(s=0.4):
            await pilot.pause(s)
            await app.workers.wait_for_complete()

        def save(name: str) -> None:
            path = out / f"{name}.svg"
            svg = scrub(app.export_screenshot(title="geodatalab"))
            # rsvg drops the spaces between text runs unless told to keep them
            path.write_text(svg.replace("<svg ", '<svg xml:space="preserve" ', 1), encoding="utf-8")
            made.append(path)

        async def pick(name: str) -> None:
            table = app.query_one("#workbenches")
            table.move_cursor(row=table.get_row_index(name))
            await pause(0.8)

        async def tab(pane: str, wait=0.6) -> None:
            app.query_one("#tabs").active = pane
            await pause(wait)

        async def expand(cid: str) -> None:
            c = app.query_one(f"#{cid}")
            c.collapsed = False
            await pause(0.5)
            c.scroll_visible(animate=False, top=True)
            await pause(0.3)

        async def key(k: str, wait=0.6) -> None:
            await pilot.press(k)
            await pause(wait)

        await pause(1.5)
        await pick(running)
        save("manager")                                   # list + Overview of a running workbench

        await tab("tab-monitor", 1)
        for c in ("c-procs",):
            app.query_one(f"#{c}").collapsed = False
        await pilot.pause(24)                             # let the graphs fill (a sample every 2 s)
        save("monitor")

        await tab("tab-settings")
        save("settings")
        await expand("c-pkgs")
        save("settings-packages")
        app.query_one("#c-pkgs").collapsed = True
        await expand("c-data")
        save("settings-data")
        app.query_one("#c-data").collapsed = True

        await tab("tab-history", 1.5)
        save("history")
        await tab("tab-tools")
        save("gdl-tools")
        await tab("tab-gdl")
        save("gdl-settings")

        await tab("tab-overview")
        await key("question_mark")
        save("help")
        await key("escape")

        await key("k", 3)                                 # the cleaner measures first
        save("cleaner")
        await key("escape")
        await key("d", 1.5)
        save("delete")
        await key("escape")

        # the wizard: forestry, then PostGIS's step 2
        async def choose(option_id: str) -> None:
            what = app.screen.query_one("#what")
            what.highlighted = what.get_option_index(option_id)
            await pause(0.6)

        async def click(sel: str) -> None:
            while app.screen.query_one(sel).has_class("-active"):
                await pilot.pause(0.05)
            await pilot.click(sel)
            await pause(0.6)

        await key("n", 1)
        await choose("profile:forestry")
        save("wizard-1")
        await click("#next")
        save("wizard-2")
        await click("#next")
        save("wizard-3")
        await key("escape")
        await key("n", 1)
        await choose("service:postgis")
        await click("#next")
        save("wizard-postgis")
        await key("escape")

        if app_inst:
            await pick(app_inst)
            save("overview-qgis")
            await tab("tab-settings")
            app.query_one("#f-grass_from").scroll_visible(animate=False, top=True)
            await pause(0.4)
            save("settings-grass")
            await tab("tab-overview")
    return made


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--running", required=True, help="a built, running workbench")
    ap.add_argument("--app", default="", help="a QGIS workbench (Overview + GRASS link shots)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        svgs = asyncio.run(shoot(Path(tmp), a.running, a.app))
        for path in to_webp(svgs, a.out):
            print(path)


if __name__ == "__main__":
    main()
