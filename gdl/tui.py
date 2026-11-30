"""Textual TUI: pick an instance on the left, manage it on the right."""
from __future__ import annotations

import dataclasses

import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Center, Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import (Button, Checkbox, Collapsible, DataTable, Footer, Header, Input, Label,
                             OptionList, ProgressBar, RichLog, Select, SelectionList, Static, TabbedContent,
                             TabPane)
from textual.widgets.option_list import Option

from . import backends
from .backends import Backend, Pixi, backend_for, reset_runtime
from .config import (BACKENDS, FRONTENDS, INSTANCE_RE, LIMIT_KEYS, PROFILES, RUNTIMES, DataDir, GdlError,
                     Instance, Settings, bundle_info, check_data_name, container_missing, default_frontend,
                     env_size_estimate, host_platform, instance_apps, instance_frontends, pixi_platforms, profile_frontends,
                     profile_info)
from . import packages
from .monitor import Monitor, Sample, braille, human, level_style
from .cleanup import Item, delete_instance, instance_files, reclaimable
from .recipe import Recipe, export_recipe, import_recipe
from .render import NETWORK, service_url
from .templates import load as load_templates


def native_copy(text: str) -> bool:
    """Copy via the OS clipboard tool. Textual's copy_to_clipboard uses OSC 52,
    which VTE terminals (GNOME/Mint/Xfce Terminal) ignore."""
    if sys.platform == "darwin":
        cands = [["pbcopy"]]
    elif sys.platform == "win32":
        cands = [["clip"]]
    else:
        cands = ([["wl-copy"]] if os.environ.get("WAYLAND_DISPLAY") else []) + \
                ([["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
                 if os.environ.get("DISPLAY") else [])
    for argv in cands:
        if shutil.which(argv[0]):
            try:
                subprocess.run(argv, input=text, text=True, check=True, timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


def logo() -> ComposeResult:
    """The geodatalab globe (ANSI art from the original geodatalab.sh), centered, + title."""
    art = Text.from_ansi((Path(__file__).parent / "logo.ans").read_text(encoding="utf-8").rstrip("\n"))
    with Center(classes="logo"):
        yield Static(art, classes="logo-art")
    yield Static(Text.assemble(("geodatalab", "bold"), "  —  GIS Data Laboratory"), classes="logo-title")


class Graph(Widget):
    """A braille ("dot matrix") area graph of a series; redraws to its size."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.values: list[float] = []
        self.top = 100.0
        self.style_ = ""  # one colour for all rows ("" = by height)
        self.min_dot = False

    def plot(self, values: list[float], top: float, style: str = "", min_dot: bool = False) -> None:
        self.values, self.top, self.style_, self.min_dot = values, top, style, min_dot
        self.refresh()

    def render(self) -> Text:
        return braille(self.values, self.size.width, self.size.height, self.top, self.style_, self.min_dot)


def options(d: dict) -> list[tuple[str, str]]:
    return [(f"{k}  —  {v}", k) for k, v in d.items()]


class Ask(ModalScreen):
    """Yes/no question, or a text prompt when `field` is given. Dismisses with
    the answer (str / True) or None."""

    def __init__(self, question: str, field: str | None = None, value: str = ""):
        super().__init__()
        self.question, self.field, self.value = question, field, value

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self.question)
            if self.field is not None:
                yield Input(self.value, placeholder=self.field, id="answer")
            with Horizontal(classes="buttons"):
                yield Button("OK", variant="primary", id="ok", compact=True)
                yield Button("Cancel", id="cancel", compact=True)

    @on(Button.Pressed)
    @on(Input.Submitted)
    def done(self, event) -> None:
        if getattr(event, "button", None) and event.button.id == "cancel":
            self.dismiss(None)
        elif self.field is not None:
            self.dismiss(self.query_one("#answer", Input).value.strip() or None)
        else:
            self.dismiss(True)



def size_text(it: Item) -> str:
    if it.size is None:
        return "size unknown"
    return ("up to " if it.approx else "") + human(it.size) if it.size else ""


class DeleteDialog(ModalScreen):
    """Delete an instance. Its files (env/image/volume, state) go too unless
    'Keep files on disk' is ticked. Dismisses with keep_files (bool) or None."""

    def __init__(self, name: str, items: list[Item], kept: list[str], note: str = ""):
        super().__init__()
        self.inst_name, self.items, self.kept, self.note = name, items, kept, note

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(Text.assemble("Delete instance ", (self.inst_name, "bold"), "?"))
            lines = [Text("This also removes from disk:")]
            for it in self.items:
                lines.append(Text.assemble("  • ", (it.label, "bold red" if it.warn else "bold"),
                                           f"  {size_text(it)}\n    ", (it.detail, "dim")))
            lines += [Text(f"  Kept, shared: {k}", style="dim") for k in self.kept]
            lines.append(Text("\nYour workspace and data folders are never touched."))
            if self.note:
                lines.append(Text(self.note, style="dim"))
            yield Static(Text("\n").join(lines), classes="hint")
            yield Checkbox("Keep these files on disk (only forget the instance)", id="keep")
            with Horizontal(classes="buttons"):
                yield Button("Delete", variant="error", id="ok", compact=True)
                yield Button("Cancel", id="cancel", compact=True)

    @on(Button.Pressed)
    def done(self, event: Button.Pressed) -> None:
        self.dismiss(None if event.button.id == "cancel" else self.query_one("#keep", Checkbox).value)

    def key_escape(self) -> None:
        self.dismiss(None)


class Cleaner(ModalScreen):
    """Pick what to free. Nothing a configured instance needs is listed.
    Dismisses with the chosen items, or None."""

    def __init__(self, items: list[Item]):
        super().__init__()
        self.items = items

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(Text("Free disk space", style="bold"))
            if not self.items:
                yield Static("Nothing to clean — all tidy.", classes="hint")
            for n, it in enumerate(self.items):
                size = size_text(it)
                yield Checkbox(f"{it.label}  ·  {size}" if size else it.label, value=it.default, id=f"c{n}")
                yield Static(Text(it.detail, style="red" if it.warn else "dim"), classes="detail")
            yield Static("Envs, images and volumes your instances use are never listed; "
                         "workspace and data folders are never touched.", classes="hint")
            with Horizontal(classes="buttons"):
                yield Button("Free", variant="primary", id="ok", compact=True, disabled=not self.items)
                yield Button("Cancel", id="cancel", compact=True)

    def on_mount(self) -> None:
        self.total()

    @on(Checkbox.Changed)
    def total(self) -> None:
        if self.items:
            chosen = self.chosen()
            n = sum(it.size or 0 for it in chosen)
            upto = "up to " if any(it.approx for it in chosen) else ""
            self.query_one("#ok", Button).label = f"Free {upto}{human(n)}" if n else "Free"

    def chosen(self) -> list[Item]:
        return [it for n, it in enumerate(self.items) if self.query_one(f"#c{n}", Checkbox).value]

    @on(Button.Pressed)
    def done(self, event: Button.Pressed) -> None:
        self.dismiss(self.chosen() if event.button.id == "ok" else None)

    def key_escape(self) -> None:
        self.dismiss(None)


NAV_HINT = Text.assemble(
    ("Tab", "bold"), " / ", ("Shift+Tab", "bold"), "  next / previous field\n",
    ("Enter", "bold"), " or ", ("Space", "bold"), "  open a list · ",
    ("↑ ↓", "bold"), " choose · ", ("Enter", "bold"), " pick · ", ("Esc", "bold"), " close")


class Wizard(ModalScreen):
    """Create an instance in three steps: 1) what do you want (a profile, a
    service, or a recipe file), 2) how it runs (backend, front end, workspace ·
    image · recipe file), 3) its name. Dismisses with a dict, or None."""
    RECIPE = "recipe"

    def __init__(self, taken: list[str], suggested: str = ""):
        super().__init__()
        self.taken, self.suggested, self.step = taken, suggested, 1
        self.templates = load_templates()
        self.recipe: Recipe | None = None
        self.choice = ""  # profile:<key> | service:<key> | recipe

    # ── what is chosen ────────────────────────────────────────────────────────
    @property
    def profile(self) -> str:
        return self.choice.partition(":")[2] if self.choice.startswith("profile:") else ""

    @property
    def template(self) -> str:
        return self.choice.partition(":")[2] if self.choice.startswith("service:") else ""

    @property
    def is_recipe(self) -> bool:
        return self.choice == self.RECIPE

    def runs_on(self, profile: str) -> dict[str, str]:
        """backend -> "" if it can run this profile here, else why not."""
        here, plats = host_platform(), pixi_platforms(profile)
        return {"pixi": "" if here in plats else f"only on {', '.join(plats)} (this is {here})",
                "container": " ".join(container_missing(profile))}

    # ── layout ────────────────────────────────────────────────────────────────
    def compose(self) -> ComposeResult:
        items: list = [Option(Text("WORK WITH DATA", style="bold"), disabled=True)]
        items += [Option(f"  {self.label(k)}", id=f"profile:{k}") for k in PROFILES
                  if profile_info(k).get("group") not in ("classic", "gui")]
        items += [None, Option(Text("GUI APPS  (pixi env only)", style="bold"), disabled=True)]
        items += [Option(f"  {self.label(k)}", id=f"profile:{k}") for k in PROFILES
                  if profile_info(k).get("group") == "gui"]
        items += [None, Option(Text("CLASSIC PROFILES", style="bold"), disabled=True)]
        items += [Option(f"  {k}", id=f"profile:{k}") for k in PROFILES if profile_info(k).get("group") == "classic"]
        items += [None, Option(Text("RUN A SERVICE", style="bold"), disabled=True)]
        items += [Option(f"  {t.name}", id=f"service:{k}") for k, t in self.templates.items()]
        items += [None, Option(Text("BRING ONE", style="bold"), disabled=True),
                  Option("  From a recipe file", id=self.RECIPE)]
        with Vertical(id="dialog", classes="wizard"):
            yield Label(id="title")
            with Horizontal(id="step1", classes="step"):
                yield OptionList(*items, id="what")
                yield Static(id="details")
            with Vertical(id="step2-wb", classes="step"):
                yield Label("Runs with")
                yield Select([("-", "-")], allow_blank=False, id="backend")
                yield Static(id="backend-why", classes="hint")
                yield Label("Front end")
                yield Select([("-", "-")], allow_blank=False, id="frontend")
                yield Label("Workspace folder (your notebooks and projects)")
                yield Input(str(Path.home() / "geodatalab"), id="workspace")
            with Vertical(id="step2-recipe", classes="step"):
                yield Label("Recipe file (.gdlenv.toml)")
                yield Input(placeholder=str(Path.home() / "name.gdlenv.toml"), id="recipe-path")
                yield Static(id="recipe-info", classes="hint")
                yield Label("Workspace folder (your notebooks and projects)")
                yield Input(str(Path.home() / "geodatalab"), id="r-workspace")
                yield Vertical(id="recipe-data", classes="step")
            with Vertical(id="step2-svc", classes="step"):
                yield Label("Image")
                yield Select([("-", "-")], allow_blank=False, id="variant")
                yield Static(Text(f"Services join the '{NETWORK}' network: other containers reach "
                                  "them by instance name, pixi workbenches through localhost. Every "
                                  "workbench gets their addresses as GDL_SERVICE_<NAME>."), classes="hint")
            with Vertical(id="step3", classes="step"):
                yield Label("Name")
                yield Input(placeholder="lowercase letters, digits, -", id="name")
                yield Checkbox("Build it now (b)", True, id="build-now")
            with Horizontal(classes="buttons"):
                yield Button("Back", id="back", compact=True)
                yield Button("Next", variant="primary", id="next", compact=True)
                yield Button("Create", variant="primary", id="ok", compact=True)
                yield Button("Cancel", id="cancel", compact=True)
            yield Static(NAV_HINT, classes="hint")

    @staticmethod
    def label(profile: str) -> str:
        return {"remote-sensing": "Remote sensing", "data": "Data wrangling", "climate": "Climate and weather",
                "urban": "Networks and urban form", "cartography": "Cartography and web maps",
                "teaching": "Teaching (light)", "minimal": "Minimal (just Python)",
                "qgis": "QGIS (latest)", "qgis-ltr": "QGIS LTR (long-term release)",
                "grass-gis": "GRASS GIS"}.get(profile, profile.capitalize())

    def on_mount(self) -> None:
        what = self.query_one("#what", OptionList)
        what.highlighted = next(i for i in range(what.option_count) if not what.get_option_at_index(i).disabled)
        self.show_step()

    # ── step 1: details of the highlighted choice ─────────────────────────────
    @on(OptionList.OptionHighlighted, "#what")
    def highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.choice = event.option.id or ""
        self.query_one("#details", Static).update(self.details())

    def details(self) -> Text:
        if self.profile:
            info, p = profile_info(self.profile), self.profile
            # estimated disk size (pixi.lock download sizes; about the same for env and image)
            n = env_size_estimate(p)
            t = Text.assemble((self.label(p) if info.get("group") != "classic" else p, "bold"),
                              (f"  ~{human(n)}" if n else "", "dim"), "\n", info.get("description", ""), "\n\n")
            # where it runs first: the bundle list below can be longer than the pane
            for be, why in self.runs_on(p).items():
                t.append(f"{be}: ", style="bold")
                t.append("yes\n" if not why else f"not here: {why}\n", style="green" if not why else "yellow")
            if info.get("group") == "gui":
                t.append("GUI app, pixi env only: Start (or a) opens it. "
                         "Its own environment: Update (u) moves it to the newest release of its line.\n\n")
            else:
                fronts = [FRONTENDS[f].split(" (")[0] for f in profile_frontends(p)]
                t.append(f"Front ends: {', '.join(fronts)}\n\n")
            for b in info.get("bundles", []):
                desc = bundle_info(b).get("description", "")
                if b not in ("base", "jupyter", "marimo"):
                    t.append(f"· {desc}\n")
            if not info.get("bundles"):
                t.append("· Python + pip only: add packages yourself\n")
            return t
        if self.template:
            tp = self.templates[self.template]
            t = Text.assemble((tp.name, "bold"), "\n", tp.description, "\n\n")
            for v, img in tp.images.items():
                t.append(f"· {v}: {img}\n")
            t.append(f"\nA container on the '{NETWORK}' network; port {tp.port} inside.\n")
            return t
        if self.is_recipe:
            return Text.assemble(("From a recipe file", "bold"), "\n",
                                 "An environment exported with Export recipe (e), on this or another "
                                 "machine: the same settings and exact package versions.")
        return Text("")

    # ── steps ─────────────────────────────────────────────────────────────────
    def show_step(self) -> None:
        svc, rec = bool(self.template), self.is_recipe
        names = {1: "What do you want?", 2: "How should it run?", 3: "Name it"}
        self.query_one("#title", Label).update(Text.assemble(
            ("New instance", "bold"), f" — step {self.step} of 3: {names[self.step]}",
            ("" if self.step == 1 else f"   {self.summary()}", "dim")))
        self.query_one("#step1").display = self.step == 1
        self.query_one("#dialog").set_class(self.step == 1, "list")  # tall for the list; steps 2-3 fit their fields
        self.query_one("#step2-wb").display = self.step == 2 and bool(self.profile)
        self.query_one("#step2-recipe").display = self.step == 2 and rec
        self.query_one("#step2-svc").display = self.step == 2 and svc
        self.query_one("#step3").display = self.step == 3
        self.query_one("#build-now").display = not svc
        for b, show in (("#back", self.step > 1), ("#next", self.step < 3), ("#ok", self.step == 3)):
            self.query_one(b).display = show
        focus = {1: "#what", 2: "#variant" if svc else "#recipe-path" if rec else "#backend", 3: "#name"}[self.step]
        self.query_one(focus).focus()

    def summary(self) -> str:
        """What is being made, for the step titles: 'Forestry · pixi · JupyterLab'."""
        if self.profile:
            info = profile_info(self.profile)
            parts = [self.label(self.profile) if info.get("group") != "classic" else self.profile]
            if self.step == 3:
                fe = self.query_one("#frontend", Select).value
                parts += [str(self.query_one("#backend", Select).value), FRONTENDS.get(str(fe), "").split(" (")[0]]
            return " · ".join(parts)
        if self.template:
            return self.templates[self.template].name
        return "from a recipe file"

    def prepare_step2(self) -> None:
        if self.profile:
            runs = self.runs_on(self.profile)
            sel = self.query_one("#backend", Select)
            sel.set_options([(f"{be}  —  {BACKENDS[be]}" if not why else f"{be}  —  not available", be)
                             for be, why in runs.items()])
            sel.value = next((be for be, why in runs.items() if not why), "pixi")
            fe = self.query_one("#frontend", Select)
            fe.set_options([(FRONTENDS[f], f) for f in profile_frontends(self.profile)])
            fe.value = default_frontend(self.profile)
            self.backend_why()
        elif self.template:
            t = self.templates[self.template]
            sel = self.query_one("#variant", Select)
            sel.set_options([(f"{v}  —  {img}", v) for v, img in t.images.items()])
            sel.value = next(iter(t.images))

    @on(Select.Changed, "#backend")
    def backend_why(self) -> None:
        if not self.profile:
            return
        be = self.query_one("#backend", Select).value
        why = self.runs_on(self.profile).get(str(be), "")
        self.query_one("#backend-why", Static).update(Text(f"Not available: {why}", style="yellow") if why else "")

    def suggest_name(self) -> str:
        base = (self.profile or self.template or (self.recipe.name if self.recipe else "") or "workbench")
        base = re.sub(r"[^a-z0-9-]", "-", base.lower()).strip("-")[:28] or "workbench"
        name, n = base, 2
        while name in self.taken:
            name, n = f"{base}-{n}", n + 1
        return name

    @on(OptionList.OptionSelected, "#what")
    @on(Button.Pressed, "#next")
    @on(Input.Submitted, "#workspace")
    @on(Input.Submitted, "#r-workspace")
    def go_next(self) -> None:
        if self.step == 1:
            if not self.choice:
                return
            self.prepare_step2()
            self.step = 2
        elif self.step == 2:
            if self.profile:
                why = self.runs_on(self.profile).get(str(self.query_one("#backend", Select).value), "")
                if why:
                    self.notify(f"Can't run here: {why}", severity="error")
                    return
            if self.is_recipe and not self.recipe:
                self.notify("Pick a recipe file first.", severity="error")
                return
            self.query_one("#name", Input).value = self.suggest_name()
            self.step = 3
        else:
            return
        self.show_step()

    @on(Button.Pressed, "#back")
    def back(self) -> None:
        self.step = max(1, self.step - 1)
        self.show_step()

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    def key_escape(self) -> None:
        self.dismiss(None)

    @property
    def name_value(self) -> str:
        return self.query_one("#name", Input).value.strip()

    @on(Input.Changed, "#recipe-path")
    def load_recipe(self, event: Input.Changed) -> None:
        """Read the recipe as soon as the path points at a file; ask a path per data folder."""
        path = Path(event.value.strip()).expanduser()
        info = self.query_one("#recipe-info", Static)
        box = self.query_one("#recipe-data", Vertical)
        if not path.is_file():
            self.recipe = None
            info.update("")
            box.remove_children()
            return
        try:
            self.recipe = Recipe.load(path)
        except (GdlError, OSError, UnicodeDecodeError) as e:
            self.recipe = None
            info.update(Text(str(e), style="red"))
            box.remove_children()
            return
        r = self.recipe
        info.update(Text.assemble((f"Recipe '{r.name}'", "bold"), f": {r.summary()}"))
        box.remove_children()
        for n, d in enumerate(r.data):
            box.mount(Label(f"Data folder '{d['name']}'{' (ro)' if d.get('ro') else ''}: its path here "
                            "(empty = skip)"))
            box.mount(Input(placeholder="/path/to/folder", id=f"rd-{n}"))

    @on(Button.Pressed, "#ok")
    @on(Input.Submitted, "#name")
    def create(self) -> None:
        if self.step != 3:
            return
        name = self.name_value
        if not INSTANCE_RE.match(name):
            self.notify("Name: lowercase letters, digits and '-'.", severity="error")
            return
        if name in self.taken:
            self.notify(f"Instance '{name}' already exists.", severity="error")
            return
        answer = {"name": name, "template": self.template, "variant": "",
                  "build": self.query_one("#build-now", Checkbox).value}
        if self.is_recipe:
            answer |= {"recipe": self.recipe,
                       "workspace": str(Path(self.query_one("#r-workspace", Input).value).expanduser()),
                       "data": {d["name"]: self.query_one(f"#rd-{n}", Input).value.strip()
                                for n, d in enumerate(self.recipe.data)}}
        elif self.template:
            answer["variant"] = self.query_one("#variant", Select).value
        else:
            answer |= {"backend": self.query_one("#backend", Select).value, "profile": self.profile,
                       "frontend": self.query_one("#frontend", Select).value,
                       "workspace": str(Path(self.query_one("#workspace", Input).value).expanduser())}
        self.dismiss(answer)


class GeodatalabApp(App):
    TITLE = "geodatalab"
    CSS = """
    #tabs { width: 1fr; }
    #side { width: 44; border-right: solid $primary-darken-2; }
    #side Label { padding: 0 1; text-style: bold; }
    .logo { height: auto; padding-top: 1; }
    .logo-art { width: auto; }
    .logo-title { width: 1fr; text-align: center; padding-bottom: 1; }
    .hint { color: $text-muted; padding-top: 1; height: auto; }
    #overview { padding: 1 2; height: auto; }
    .buttons { height: auto; padding: 1 1 0 1; }
    .buttons Button { margin-right: 2; min-width: 0; width: auto; padding: 0 2; }
    .form { grid-size: 2; grid-columns: 18 1fr; grid-rows: auto; padding: 1 2; height: auto; grid-gutter: 0 1; }
    .form Label { padding-top: 1; }
    #limits { margin: 0 1; }
    #limits .form { padding: 0 1; }
    #gdl-settings .hint, #settings-hint { padding: 0 2; }
    #gdl-settings .title { text-style: bold; padding: 1 2 0 2; }
    #data-add { height: auto; padding: 0 1; }
    #data-add Input { width: 1fr; }
    #data-add #d-name { width: 20; }
    #data-add Checkbox, #data-add Button { width: auto; }
    #data-add Button { margin: 1 0 0 1; }
    #data { height: auto; max-height: 12; }
    #c-data, #limits, #c-pkgs { margin: 0 1; }
    #c-pkgs .hint { padding: 0 0 1 0; }
    #pk-bundles { height: auto; max-height: 16; }
    #c-data .hint { padding: 0 0 1 0; }
    #monitor { padding: 0 1; }
    #progress-row { height: 1; margin: 0 1 1 1; display: none; }
    #progress-row.on { display: block; }
    #progress-what { width: auto; padding-right: 2; }
    .m-head { padding-top: 1; height: auto; }
    .m-label { height: auto; margin-top: 1; }
    #m-graphs { height: auto; }
    #m-graphs Vertical { width: 1fr; height: auto; }
    #m-graphs Vertical:first-child { padding-right: 2; }
    #m-graphs Vertical:last-child { border-left: vkey $primary-darken-2; padding-left: 2; }
    Graph { height: 5; width: 1fr; }
    #m-note { color: $text-muted; height: auto; }
    #m-kernels { height: auto; max-height: 12; }
    #m-procs { height: 16; }
    #logs { height: 18; }
    #logs-head { color: $text-muted; }
    #tabs #tabs-list-bar, #tabs #tabs-list { width: 1fr; }
    #tabs .tab-spacer { width: 1fr; height: 1; }
    #tools { padding: 1 2; height: auto; }
    #tools .title { text-style: bold; }
    #tools .hint { padding-top: 0; }
    #dialog { width: 72; height: auto; max-height: 100%; overflow-y: auto; padding: 1 2; border: thick $primary; background: $surface; }
    Ask, Wizard { align: center middle; }
    #dialog.wizard { width: 60%; min-width: 104; }
    #dialog.wizard.list { height: 60%; min-height: 32; }
    #step1 { height: 1fr; min-height: 10; }
    #what { width: 42; height: 100%; }
    #details { width: 1fr; height: 100%; padding: 0 0 0 2; overflow-y: auto; }
    .step { height: auto; }
    #dialog .buttons { padding: 1 0 0 0; }
    #dialog .buttons Button { margin-right: 2; }
    DeleteDialog, Cleaner { align: center middle; }
    #dialog .detail { padding: 0 0 0 4; height: auto; }
    """
    BINDINGS = [
        Binding("s", "start", "Start"), Binding("x", "stop", "Stop"), Binding("r", "restart", "Restart"),
        Binding("o", "open", "Open"), Binding("c", "copy", "Copy URL"), Binding("h", "shell", "Shell"),
        Binding("b", "build", "Build"), Binding("l", "lock", "Lock"), Binding("u", "update", "Update"),
        Binding("f", "follow", "Log"), Binding("n", "new", "New inst."), Binding("d", "delete", "Del inst."),
        Binding("k", "cleanup", "Free space", show=False), Binding("e", "export", "Export", show=False),
        Binding("a", "app", "Open app", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, instance: str = "default"):
        super().__init__()
        self.settings = Settings()
        names = self.names()
        self.current = instance if instance in names or not names else names[0]
        self.follow_stop: threading.Event | None = None
        self._following = ""
        self.monitor = Monitor()
        self.busy = ""  # the operation running now ("" = none), see op()
        self.app_news: dict[str, dict[str, str]] = {}  # instance -> {app: newer version} (Check for updates)
        self.theme = self.settings.gdl.get("theme") or "gruvbox"
        if self.theme not in self.available_themes:
            self.theme = "gruvbox"

    INSTANCE_ACTIONS = {"start", "stop", "restart", "open", "copy", "shell", "build", "lock", "update",
                        "follow", "delete", "export", "app"}

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Instance commands are greyed out in the footer (None) until an instance exists."""
        if action in self.INSTANCE_ACTIONS and self.current not in self.names():
            return None
        return True

    def names(self) -> list[str]:
        """Instances to show: none before geodatalab.toml exists (the CLI treats
        that as an implicit default instance; the TUI offers the wizard)."""
        return self.settings.names() if self.settings.exists else []

    # ── layout ─────────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="side"):
                yield from logo()
                yield Label("Instances")
                yield DataTable(id="instances", cursor_type="row", zebra_stripes=True)
            with TabbedContent(id="tabs"):
                with TabPane("Overview", id="tab-overview"), VerticalScroll():
                    yield Static(id="overview")
                    with Horizontal(classes="buttons"):
                        for name in ("start", "stop", "restart", "open", "copy"):
                            yield Button(name.capitalize() if name != "copy" else "Copy URL", id=f"do-{name}",
                                         compact=True)
                        yield Button("New instance…", variant="primary", id="do-new", compact=True)
                    with Horizontal(classes="buttons", id="app-buttons"):
                        yield Button("Open app", variant="primary", id="do-app", compact=True)
                        yield Button("Check for updates", id="do-appcheck", compact=True)
                        yield Button("Add to app menu", id="do-menu", compact=True)
                    with Horizontal(classes="buttons"):
                        yield Button("Export recipe…", id="do-export", compact=True)
                with TabPane("Monitor", id="tab-monitor"), VerticalScroll(id="monitor"):
                    yield Static(id="m-inst-head", classes="m-head")
                    with Horizontal(id="m-graphs"):
                        with Vertical():
                            yield Static(id="m-cpu-label", classes="m-label")
                            yield Graph(id="m-cpu")
                        with Vertical():
                            yield Static(id="m-mem-label", classes="m-label")
                            yield Graph(id="m-mem")
                    yield Static(id="m-note")
                    with Collapsible(title="Notebooks", id="c-kernels", collapsed=False):
                        yield DataTable(id="m-kernels", cursor_type="row", zebra_stripes=True)
                    with Collapsible(title="Processes", id="c-procs"):
                        yield DataTable(id="m-procs", cursor_type="row", zebra_stripes=True)
                    with Collapsible(title="Log", id="c-log"):
                        yield Static(id="logs-head")
                        yield RichLog(id="logs", wrap=True, max_lines=5000)
                with TabPane("Settings", id="tab-settings"), VerticalScroll():
                    yield Static("Settings of the selected instance. Settings for gdl itself: GDL Settings.",
                                 classes="hint", id="settings-hint")
                    with Grid(id="form", classes="form"):
                        # class "wb": workbenches only, "svc": services only
                        yield Label("Backend", classes="wb")
                        yield Select(options(BACKENDS), allow_blank=False, id="f-backend", classes="wb")
                        yield Label("Profile", classes="wb")
                        yield Select(options(PROFILES), allow_blank=False, id="f-profile", classes="wb")
                        yield Label("Front end", classes="wb")
                        yield Select(options(FRONTENDS), allow_blank=False, id="f-frontend", classes="wb")
                        yield Label("Image", classes="svc")
                        yield Input(id="f-image", classes="svc", placeholder="e.g. docker.io/postgis/postgis:17-3.5-alpine")
                        yield Label("Port", id="l-port"); yield Input(id="f-port", type="integer")
                        yield Label("Environment", classes="svc")
                        yield Input(id="f-env", classes="svc", placeholder="KEY=value; KEY2=value")
                        yield Label("Workspace", classes="wb"); yield Input(id="f-workspace", classes="wb")
                        yield Label("Opens in", classes="wb")
                        yield Input(id="f-open", classes="wb", placeholder="workspace, data/<name> or empty")
                        yield Label("Image tag", classes="wb")
                        yield Input(id="f-image_tag", classes="wb", placeholder="container: latest")
                        yield Label("App settings", classes="wb app", id="l-app_profile")
                        yield Select([("Your normal QGIS / GRASS settings and plugins", ""),
                                      ("Own for this instance (kept in .gdl/<name>/app-profile)", "own")],
                                     allow_blank=False, id="f-app_profile", classes="wb app")
                    with Collapsible(title="Container limits", id="limits"):
                        with Grid(classes="form"):
                            yield Label("Shared mem."); yield Input(id="f-shm_size", placeholder="/dev/shm, e.g. 2g")
                            yield Label("Memory");      yield Input(id="f-memory", placeholder="limit, e.g. 16G")
                            yield Label("Memory res."); yield Input(id="f-memory_reserve", placeholder="e.g. 4G")
                            yield Label("CPUs");        yield Input(id="f-cpus", placeholder="e.g. 6")
                    with Horizontal(classes="buttons"):
                        yield Button("Save", variant="primary", id="save", compact=True)
                    with Collapsible(title="Packages", id="c-pkgs"):
                        yield Static("pixi only. Tick bundles, add any conda-forge package (or pypi:<name>), "
                                     "Apply: the instance gets its own env (locked for this machine, current "
                                     "versions kept) and is rebuilt. Other instances are not affected.",
                                     classes="hint", id="pk-hint")
                        yield SelectionList(id="pk-bundles")
                        yield Input(id="pk-extras", placeholder="extra packages, e.g. qgis \"pyproj>=3.7\" pypi:viewinline")
                        with Horizontal(classes="buttons"):
                            yield Button("Apply…", variant="primary", id="pk-apply", compact=True)
                            yield Button("Back to the profile…", id="pk-reset", compact=True)
                    with Collapsible(title="Data folders", id="c-data"):
                        yield Static("Mounted at data/<name> next to the workspace. Changes here are saved "
                                     "at once (restart to apply).", classes="hint")
                        yield DataTable(id="data", cursor_type="row")
                        with Horizontal(id="data-add"):
                            yield Input(placeholder="name", id="d-name")
                            yield Input(placeholder="/path/to/folder", id="d-path")
                            yield Checkbox("read-only", id="d-ro")
                            yield Button("Add", id="d-add", compact=True)
                        with Horizontal(classes="buttons"):
                            yield Button("Remove", id="d-rm", compact=True)
                            yield Button("Toggle read-only", id="d-toggle", compact=True)
                            yield Button("Jupyter opens here", id="d-open", compact=True)
                with TabPane("GDL Tools", id="tab-tools"), VerticalScroll():
                    with Vertical(id="tools"):
                        yield Label("Free disk space", classes="title")
                        yield Static("Lists what can go without affecting any instance — pixi download cache, "
                                     "unused envs and images, leftovers of deleted instances — with sizes. "
                                     "You pick; workspace and data folders are never touched. (Shortcut: k)",
                                     classes="hint")
                        with Horizontal(classes="buttons"):
                            yield Button("Free disk space…", id="do-cleanup", compact=True)
                with TabPane("GDL Activity", id="tab-activity"):
                    with Horizontal(id="progress-row"):
                        yield Static(id="progress-what")
                        yield ProgressBar(id="progress", show_eta=False)
                    yield RichLog(id="activity", wrap=True, max_lines=5000)
                with TabPane("GDL Settings", id="tab-gdl"), VerticalScroll(id="gdl-settings"):
                    yield Static("Settings for gdl itself — they apply to every instance.", classes="hint")
                    yield Label("pixi environments", classes="title")
                    yield Static("Where pixi installs environments (pixi's detached-environments, stored in "
                                 ".pixi/config.toml of this checkout). Move them off the checkout when it is on "
                                 "a drive that can't run programs (noexec).", classes="hint")
                    with Grid(classes="form"):
                        yield Label("Location")
                        yield Select([("In the checkout (.pixi/envs)", "checkout"),
                                      ("pixi's cache folder", "cache"), ("A folder of my choice", "folder")],
                                     allow_blank=False, id="g-location")
                        yield Label("Folder", id="g-folder-label")
                        yield Input(id="g-folder", placeholder="/path/to/pixi-envs")
                    yield Static(id="g-where", classes="hint")
                    yield Label("Containers", classes="title")
                    with Grid(classes="form"):
                        yield Label("Runtime")
                        yield Select([(v, k) for k, v in RUNTIMES.items()], allow_blank=False, id="g-runtime")
                    yield Label("Look", classes="title")
                    with Grid(classes="form"):
                        yield Label("Theme")
                        yield Select([(t, t) for t in sorted(self.available_themes)], allow_blank=False,
                                     id="g-theme")
                    with Horizontal(classes="buttons"):
                        yield Button("Save", variant="primary", id="g-save", compact=True)
        yield Footer()

    def on_mount(self) -> None:
        self.columns = self.query_one("#instances", DataTable).add_columns("Instance", "Kind", "Port", "State")
        self.query_one("#data", DataTable).add_columns("Name", "Read-only", "Path")
        self.query_one("#instances", DataTable).focus()
        self.show_instance()
        self.refresh_states()
        self.set_interval(5, self.refresh_states)
        self.query_one("#m-kernels", DataTable).add_columns("Notebook", "State", "CPU %", "Memory",
                                                             "Procs", "Threads", "PID")
        self.query_one("#m-procs", DataTable).add_columns("PID", "CPU %", "Threads", "Memory", "Command")
        self.set_interval(2, self.tick_monitor)
        # push the GDL tabs to the right end of the tab bar (Tabs only counts Tab widgets)
        tools = self.query_one("#tabs #--content-tab-tab-tools")
        tools.parent.mount(Static(classes="tab-spacer"), before=tools)
        self.show_gdl_settings()

    # ── state ──────────────────────────────────────────────────────────────────

    @property
    def inst(self) -> Instance:
        return self.settings.get(self.current)

    def backend(self) -> Backend:
        return backend_for(self.settings, self.inst)

    @work(thread=True, exclusive=True, group="refresh")
    def refresh_states(self) -> None:
        if self.current not in self.names():
            self.call_from_thread(self.paint_states, [], "", None)
            return
        rows = []
        for n in self.names():
            inst = self.settings.get(n)
            be = backend_for(self.settings, inst)
            running = be.is_running()
            kind = inst.template if inst.is_service else inst.backend
            if not inst.is_service and inst.frontend == "none" and instance_apps(inst):  # a GUI app instance
                state = "open" if be.apps_running() else "closed"
            else:
                state = (be.health() or "running") if running else ("app open" if be.apps_running() else "stopped")
            rows.append((n, kind, str(inst.port) if inst.needs_port else "—", state))
        url, be, i = "", self.backend(), self.inst
        try:
            if i.is_service:  # connection info is useful even while stopped
                url = f"{be.url()}\n{service_url(i, internal=True)}"
            elif be.is_running() and i.frontend != "none":
                url = be.url()
            extra = be.status()
            if apps := instance_apps(i):
                vers, opened, newer = be.app_versions(), be.apps_running(), self.app_news.get(i.name, {})
                extra = [f"App:      {a['label']} {vers.get(a['label'], '(not installed — build it)')}"
                         + ("  · open" if a["label"] in opened else "")
                         + (f"  · {newer[a['label']]} available: Update (u)" if a["label"] in newer
                            and newer[a["label"]] != vers.get(a["label"]) else "")
                         for a in apps] + extra
        except GdlError as e:
            extra = [str(e)]
        self.call_from_thread(self.paint_states, rows, url, extra)

    def paint_states(self, rows, url, extra) -> None:
        self.refresh_bindings()  # instances may have appeared/disappeared
        table = self.query_one("#instances", DataTable)
        colours = {"healthy": "green", "running": "green", "starting": "yellow", "stopped": "red", "app open": "green",
                   "open": "green", "closed": "dim"}
        cells = [(r[0], r[1], r[2], Text(r[3], style=colours.get(r[3], "yellow"))) for r in rows]
        names = [r[0] for r in rows]
        if names != [k.value for k in table.rows]:  # instances added/removed: rebuild
            table.clear()
            for c in cells:
                table.add_row(*c, key=c[0])
            if self.current in names:
                table.move_cursor(row=names.index(self.current))
        else:  # same instances: update in place, the cursor stays put
            for c in cells:
                for col, value in zip(self.columns[1:], c[1:]):
                    table.update_cell(c[0], col, value)
        empty = self.current not in names
        for b in ("start", "stop", "restart", "open", "copy", "export"):  # nothing to act on yet
            self.query_one(f"#do-{b}").display = not empty
        apps = [] if empty else instance_apps(self.inst)
        self.query_one("#app-buttons").display = bool(apps)
        if apps and self.inst.frontend == "none":  # just an app: nothing to start, stop or browse
            for b in ("start", "stop", "restart", "open", "copy"):
                self.query_one(f"#do-{b}").display = False
        if apps:
            self.query_one("#do-app", Button).label = f"Open {apps[0]['label']}" if len(apps) == 1 else "Open app"
            menu = self.query_one("#do-menu", Button)
            menu.display = sys.platform.startswith("linux")
            menu.label = "Remove from app menu" if self.backend().in_menu() else "Add to app menu"
        if empty:
            self.query_one("#overview", Static).update(Text.assemble(
                ("Welcome to geodatalab", "bold"), "\n\nNo instances yet. Press ", ("n", "bold"),
                " (or New instance below) and pick what you want to do:\n",
                "  • work with data: forestry, remote sensing, climate, cartography, … or just Python\n",
                "  • run a service, such as a PostGIS database\n",
                "  • bring an environment from a recipe file"))
            return
        i = self.inst
        state = dict((r[0], r[3]) for r in rows).get(self.current, "?")
        # Text objects, not markup: paths and URLs may contain [ ] characters
        if i.is_service:
            local, internal = (url.split("\n") + [""])[:2]
            lines = [Text.assemble((i.name, "bold"), f"   {i.template} · {i.image} · port {i.port}"),
                     Text.assemble("State:      ", (state, colours.get(state, "yellow"))),
                     Text.assemble("This machine: ", (local, "bold"), "   (pixi workbenches, GUI apps)"),
                     Text.assemble("Containers:   ", (internal, "bold"), "   (container workbenches)"),
                     Text(f"In notebooks: os.environ['GDL_SERVICE_{i.name.upper().replace('-', '_')}']")]
        elif i.frontend == "none" and instance_apps(i):  # a GUI app: no server, port or URL
            lines = [Text.assemble((i.name, "bold"), f"   {i.backend} · {i.profile} · GUI app"),
                     Text.assemble("State:      ", (state, colours.get(state, "yellow")),
                                   "   (Open it with a — installs it first if needed)" if state == "closed" else ""),
                     Text.assemble("Workspace:  ", i.workspace or ("not set", "red"))]
        else:
            lines = [Text.assemble((i.name, "bold"), f"   {i.backend} · {i.profile} · {i.frontend}"
                                   + (f" · port {i.port}" if i.needs_port else "")),
                     Text.assemble("State:      ", (state, colours.get(state, "yellow"))),
                     Text.assemble("URL:        ", (url, f"link {url}") if url else "—"),
                     Text.assemble("Workspace:  ", i.workspace or ("not set", "red"))]
        lines += [Text(f"Data:       {d.name} → {d.path}{'  (ro)' if d.ro else ''}") for d in i.data]
        if extra:
            lines += [Text(""), *map(Text, extra)]
        self.query_one("#overview", Static).update(Text("\n").join(lines))

    # ── monitor ────────────────────────────────────────────────────────────────

    def tick_monitor(self) -> None:
        if self.query_one("#tabs", TabbedContent).active == "tab-monitor" and self.current in self.names():
            self.sample_monitor()

    @on(TabbedContent.TabActivated, "#tabs")
    def tab_changed(self, event: TabbedContent.TabActivated) -> None:
        if event.pane.id == "tab-monitor":
            self.tick_monitor()
        self.follow_logs()  # starts on the Logs tab, stops when leaving it

    @work(thread=True, exclusive=True, group="monitor")
    def sample_monitor(self) -> None:
        name, be = self.current, self.backend()
        try:
            s = self.monitor.sample(be)
        except Exception as e:  # never let a probe hiccup kill the TUI
            s = Sample(note=f"Monitor error: {e}")
        self.call_from_thread(self.paint_monitor, name, s)

    def paint_monitor(self, name: str, s: Sample) -> None:
        if name != self.current:
            return
        # this instance: its processes (pixi: Jupyter's tree; container: the whole container)
        cpu, rss = self.monitor.history(name)
        scope = "Jupyter, its kernels and what they start" if self.inst.backend == "pixi" \
            and not self.inst.is_service else "everything in its container"
        self.query_one("#m-inst-head", Static).update(Text.assemble(
            (name, "bold"), "   ", (scope if s.running else "stopped", "dim")))
        if not s.running:  # no stale history: nothing of this instance is running
            for g in ("#m-cpu", "#m-mem"):
                self.query_one(g, Graph).plot([], 1.0)
            self.query_one("#m-cpu-label", Static).update(Text("CPU —", style="dim"))
            self.query_one("#m-mem-label", Static).update(Text("Memory —", style="dim"))
            self.query_one("#m-note", Static).update("")
            self._fill(self.query_one("#m-kernels", DataTable), [])
            self._fill(self.query_one("#m-procs", DataTable), [])
            self.query_one("#c-kernels", Collapsible).title = "Notebooks"
            self.query_one("#c-procs", Collapsible).title = "Processes"
            return
        # full scale = what the instance may use: its CPU limit, else every core
        cores = s.cpu_limit or s.cores or 1
        share = s.cpu / (cores * 100)
        self.query_one("#m-cpu-label", Static).update(Text.assemble(
            "CPU ", (f"{s.cpu / 100:.1f} cores", level_style(share)),
            f" busy of {cores:g}{' (limit)' if s.cpu_limit else ''} ({share:.0%})"))
        self.query_one("#m-cpu", Graph).plot(cpu, cores * 100.0, min_dot=True)
        limit = s.mem_limit
        self.query_one("#m-mem-label", Static).update(Text.assemble(
            "Memory ", (human(s.rss), level_style(s.rss / limit if limit else 0)),
            f" of {human(limit)}" if limit else ""))
        # full height = what the instance may use: its container limit, else the machine's RAM
        top = float(limit or max(rss or [1]))
        self.query_one("#m-mem", Graph).plot(rss, top, level_style(s.rss / top), min_dot=True)
        self.query_one("#m-note", Static).update(s.note)

        home = str(Path.home())
        busy = {"busy": "yellow", "idle": "green", "starting": "yellow", "background": "yellow"}
        self._fill(self.query_one("#m-kernels", DataTable), [
            (k["id"], [k["path"], Text(k["state"], style=busy.get(k["state"], "red")),
                       f"{k['cpu']:.1f}", human(k["rss"]) if k["rss"] else "", str(k.get("procs", "")),
                       str(k.get("threads", "")), str(k["pid"])])
            for k in s.kernels])
        self.query_one("#c-kernels", Collapsible).title = f"Notebooks ({len(s.kernels)})"
        notebooks = {k["id"]: k["path"] for k in s.kernels}

        def command(p: dict) -> str:
            if p["kernel"] in notebooks:
                return f"kernel · {notebooks[p['kernel']]}"
            # /long/env/bin/python …/bin/jupyter lab → python jupyter lab
            words = [Path(w).name if "/bin/" in w or "\\bin\\" in w else w for w in p["cmd"].split()]
            return " ".join(words).replace(home, "~")[:200]

        procs = sorted(s.procs, key=lambda p: (-p["cpu"], -p["rss"]))[:100]
        self._fill(self.query_one("#m-procs", DataTable), [
            (str(p["pid"]), [str(p["pid"]), f"{p['cpu']:.1f}", str(p.get("threads", "")), human(p["rss"]),
                             command(p)]) for p in procs])
        self.query_one("#c-procs", Collapsible).title = f"Processes ({len(s.procs)})"

    @staticmethod
    def _fill(table: DataTable, rows: list[tuple[str, list]]) -> None:
        """Replace the rows, keeping the cursor on the same key if it's still there."""
        keep = None
        if table.row_count and table.cursor_row < table.row_count:
            keep = table.coordinate_to_cell_key((table.cursor_row, 0)).row_key.value
        table.clear()
        for key, cells in rows:
            table.add_row(*cells, key=key)
        keys = [k for k, _ in rows]
        if keep in keys:
            table.move_cursor(row=keys.index(keep), animate=False)

    def show_instance(self) -> None:
        if self.follow_stop is None or self.follow_stop.is_set() or self._following != self.current:
            self.follow_logs()
        if self.current not in self.names():
            return
        i = self.inst
        for w in self.query(".wb"):
            w.display = not i.is_service
        for w in self.query(".svc"):
            w.display = i.is_service
        for key in ("backend", "profile", "app_profile"):
            self.query_one(f"#f-{key}", Select).value = getattr(i, key)
        for w in self.query(".app"):
            w.display = bool(instance_apps(i))
        self.container_fields(i.backend if not i.is_service else "container")
        self.frontend_choices(i.profile, i.frontend)
        for key in ("port", "workspace", "open", "image_tag", "image", "shm_size", "memory", "memory_reserve", "cpus"):
            self.query_one(f"#f-{key}", Input).value = str(getattr(i, key))
        self.query_one("#f-env", Input).value = "; ".join(f"{k}={v}" for k, v in i.env.items())
        self.query_one("#limits", Collapsible).collapsed = not any(getattr(i, k) for k in (*LIMIT_KEYS, "shm_size"))
        table = self.query_one("#data", DataTable)
        table.clear()
        for d in i.data:
            table.add_row(d.name, "yes" if d.ro else "", d.path, key=d.name)
        self.query_one("#c-data", Collapsible).title = f"Data folders ({len(i.data)})" if i.data else "Data folders"
        self.show_packages(i)

    def show_packages(self, i: Instance) -> None:
        self.query_one("#c-pkgs").display = not i.is_service and i.backend == "pixi"
        if i.is_service or i.backend != "pixi":
            return
        picked, extras = packages.current(i)
        sl = self.query_one("#pk-bundles", SelectionList)
        sl.clear_options()
        sl.add_options([(f"{b:12} {packages.describe(b)}", b, b in picked) for b in packages.bundles()])
        self.query_one("#pk-extras", Input).value = " ".join(extras)
        own = picked != list(profile_info(i.profile).get("bundles", [])) or extras
        self.query_one("#c-pkgs", Collapsible).title = "Packages (own mix)" if own else "Packages"

    def apply_packages(self, picked: list[str], extras: list[str]) -> None:
        i = self.inst
        change = packages.diff(i, picked, extras)
        if not change:
            self.notify("No changes to apply.")
            return
        self.push_screen(Ask(f"Change the packages of '{i.name}' ({change}), solve and rebuild its env?"),
                         lambda ok: ok and self.op(f"Packages {change}", "apply_packages",
                                                   picked=picked, extras=extras))

    @on(Button.Pressed, "#pk-apply")
    def _pk_apply(self) -> None:
        self.apply_packages(list(self.query_one("#pk-bundles", SelectionList).selected),
                            packages.parse_extras(self.query_one("#pk-extras", Input).value))

    @on(Button.Pressed, "#pk-reset")
    def _pk_reset(self) -> None:
        self.apply_packages(list(profile_info(self.inst.profile).get("bundles", [])), [])

    @on(DataTable.RowHighlighted, "#instances")
    def pick(self, event: DataTable.RowHighlighted) -> None:
        if event.cursor_row != event.data_table.cursor_row:  # stale (table was rebuilt)
            return
        if event.row_key.value != self.current:
            self.current = event.row_key.value
            self.show_instance()
            self.refresh_states()
            self.tick_monitor()

    # ── operations (run in a worker, output to the Log tab) ────────────────────

    def say(self, msg: str, style: str = "") -> None:
        self.query_one("#activity", RichLog).write(Text(msg, style=style))

    def op(self, title: str, method: str, **kwargs) -> None:
        """Run a backend operation in a worker — one at a time: a thread can't be cancelled,
        so e.g. Start while a Build still installs would run against a half-built env."""
        if self.busy:
            self.notify(f"Still busy: {self.busy}. Wait for it to finish (GDL Activity).", severity="warning")
            return
        self.busy = f"{title} [{self.current}]"
        self._op(title, method, **kwargs)

    @work(thread=True, group="op")
    def _op(self, title: str, method: str, **kwargs) -> None:
        backends.progress_hook = lambda done, total, what: self.call_from_thread(self.show_progress, done, total, what)
        try:
            self._op_body(title, method, **kwargs)
        finally:
            backends.progress_hook = None
            self.call_from_thread(self.show_progress, 0, -1, "")
            self.call_from_thread(setattr, self, "busy", "")

    def show_progress(self, done: int, total: int, what: str) -> None:
        """total > 0: a measured bar; 0: busy without a measure (solving); -1: hide."""
        row, bar = self.query_one("#progress-row"), self.query_one("#progress", ProgressBar)
        row.set_class(total >= 0, "on")
        if total < 0:
            return
        bar.update(total=total or None, progress=done)
        unit = f"  {done}/{total} packages" if "Installing" in what and total else ""
        self.query_one("#progress-what", Static).update(Text(f"{what}{unit}", style="bold"))

    def _op_body(self, title: str, method: str, **kwargs) -> None:
        self.call_from_thread(setattr, self.query_one("#tabs", TabbedContent), "active", "tab-activity")
        self.call_from_thread(self.say, f"▶ {title}  [{self.current}]", "bold cyan")
        try:
            out = lambda line: self.call_from_thread(self.say, line)  # noqa: E731
            if method == "apply_packages":
                packages.apply(self.settings, self.inst, out=out, **kwargs)
            else:
                getattr(self.backend(), method)(out, **kwargs)
            self.call_from_thread(self.say, f"✔ {title} done", "bold green")
        except GdlError as e:
            self.call_from_thread(self.say, str(e), "bold red")
            self.call_from_thread(self.notify, str(e).splitlines()[0], severity="error")
        self.call_from_thread(self.show_instance)
        self.call_from_thread(self.refresh_states)

    def action_start(self) -> None:
        if not self.refuse_unsaved("Start"):
            self.op("Start", "start")

    def action_stop(self) -> None: self.op("Stop", "stop")

    def action_restart(self) -> None:
        if not self.refuse_unsaved("Restart"):
            self.op("Restart", "restart")

    def refuse_unsaved(self, what: str) -> bool:
        """Start/Restart would run with the saved settings, not what's typed in the form."""
        changed = self.unsaved()
        if changed:
            self.notify(f"Settings has unsaved changes ({', '.join(changed)}). Save, then {what.lower()}.",
                        severity="warning", timeout=8)
        return bool(changed)
    def action_build(self) -> None: self.op(f"Build {self.inst.profile}", "build")
    def action_lock(self) -> None: self.op(f"Lock {self.inst.profile}", "lock", profiles=[self.inst.profile])

    def action_update(self) -> None:
        self.push_screen(Ask(f"Re-lock to the latest versions and rebuild '{self.inst.profile}'?"),
                         lambda ok: ok and self.op("Update", "update"))

    @work(thread=True, exclusive=True, group="op")
    def action_cleanup(self) -> None:
        self.call_from_thread(self.notify, "Measuring disk usage…", timeout=3)
        items = reclaimable(self.settings)
        self.call_from_thread(self.push_screen, Cleaner(items), self.cleanup)

    def cleanup(self, chosen: list[Item] | None) -> None:
        if chosen:
            self.free(chosen)

    @work(thread=True, exclusive=True, group="op")
    def free(self, chosen: list[Item]) -> None:
        self.call_from_thread(setattr, self.query_one("#tabs", TabbedContent), "active", "tab-activity")
        out = lambda line: self.call_from_thread(self.say, line)  # noqa: E731
        for it in chosen:
            self.call_from_thread(self.say, f"▶ Removing {it.label}", "bold cyan")
            try:
                it.action(out)
            except (GdlError, OSError) as e:
                self.call_from_thread(self.say, str(e), "bold red")
        self.call_from_thread(self.say, "✔ Clean-up done", "bold green")
        self.call_from_thread(self.notify, "Clean-up done.")
        self.call_from_thread(self.refresh_states)

    @on(Button.Pressed, "#do-start")
    def _b1(self): self.action_start()
    @on(Button.Pressed, "#do-stop")
    def _b2(self): self.action_stop()
    @on(Button.Pressed, "#do-restart")
    def _b3(self): self.action_restart()
    @on(Button.Pressed, "#do-open")
    def _b4(self): self.action_open()
    @on(Button.Pressed, "#do-copy")
    def _b5(self): self.action_copy()
    @on(Button.Pressed, "#do-new")
    def _b6(self): self.action_new()
    @on(Button.Pressed, "#do-export")
    def _b7(self): self.action_export()
    @on(Button.Pressed, "#do-app")
    def _open_app_button(self): self.action_app()
    @on(Button.Pressed, "#do-appcheck")
    def _check_updates_button(self): self.check_app_updates()

    @on(Button.Pressed, "#do-menu")
    def toggle_menu(self) -> None:
        be = self.backend()
        try:
            if be.in_menu():
                be.remove_from_menu(lambda line: self.notify(line))
            else:
                be.add_to_menu(lambda line: self.notify(line + " It may take a moment to show up.", timeout=8))
        except GdlError as e:
            self.notify(str(e), severity="error")
        self.refresh_states()

    def action_app(self) -> None:
        """Open the instance's GUI app (with several: the next one not open yet)."""
        apps = instance_apps(self.inst)
        if not apps:
            self.notify("No GUI app here. Pixi workbenches can add one in Settings → Packages "
                        "(qgis, qgis-ltr, grass).", severity="warning", timeout=8)
            return
        be = self.backend()
        opened = be.apps_running()
        app = next((a for a in apps if a["label"] not in opened), apps[0])
        if not be.installed():  # first time: a build, with its progress in GDL Activity
            self.op(f"Open {app['label']}", "launch", label=app["label"])
        elif app["label"] in opened:
            self.notify(f"{app['label']} is already open (it may be behind other windows or on another desktop).")
        else:
            self.notify(f"Opening {app['label']} … the window takes a few seconds.", timeout=6)
            self.open_app(self.current, app["label"])

    @work(thread=True, group="app")
    def open_app(self, name: str, label: str) -> None:
        """Open a GUI app without the operation machinery: no tab switch, no busy lock."""
        def fail(msg: str) -> None:
            self.call_from_thread(self.say, msg, "bold red")
            self.call_from_thread(self.notify, msg.splitlines()[0] + " (details in GDL Activity)", severity="error",
                                  timeout=10)
        try:
            backend_for(self.settings, self.settings.get(name)).launch(
                lambda line: self.call_from_thread(self.say, line), label, watch=fail)
        except GdlError as e:
            fail(str(e))
        self.call_from_thread(self.refresh_states)

    @work(thread=True, exclusive=True, group="appcheck")
    def check_app_updates(self) -> None:
        name, be = self.current, self.backend()
        self.call_from_thread(self.notify, "Asking the channels for newer releases…", timeout=4)
        newer = be.app_updates()
        self.app_news[name] = newer
        vers = be.app_versions()
        msg = ", ".join(f"{k} {vers.get(k, '?')} → {v}" for k, v in newer.items() if v != vers.get(k)) \
            or "Up to date on its release line."
        self.call_from_thread(self.notify, msg + ("  Update (u) installs it." if newer else ""), timeout=10)
        self.call_from_thread(self.refresh_states)
    @on(Button.Pressed, "#do-cleanup")
    def _b8(self): self.action_cleanup()

    def action_export(self) -> None:
        if self.inst.is_service:
            self.notify("Services have no env to export; their image is in the settings.", severity="warning")
            return
        name = self.current
        self.push_screen(Ask(f"Export the env of '{name}' as a recipe file (settings + exact package "
                             "versions, no data). Save to:", field="file",
                             value=str(Path.home() / f"{name}.gdlenv.toml")),
                         lambda path: path and self.export(name, path))

    @work(thread=True, exclusive=True, group="op")
    def export(self, name: str, path: str) -> None:
        try:
            out = export_recipe(self.settings.get(name), Path(path))
            self.call_from_thread(self.say, f"✔ Exported the env of '{name}' to {out}", "bold green")
            self.call_from_thread(self.notify, f"Exported to {out}", timeout=8)
        except (GdlError, OSError) as e:
            self.call_from_thread(self.notify, str(e), severity="error")

    @work(thread=True, group="url")
    def action_open(self) -> None:
        be = self.backend()
        if not be.is_running():
            self.call_from_thread(self.notify, "Not running.", severity="warning")
        elif not be.url().startswith("http"):
            self.call_from_thread(self.notify, "Not a web page. Copy its address (c) into your "
                                  "client or notebook.", severity="warning")
        else:
            webbrowser.open(be.url())

    @work(thread=True, group="url")
    def action_copy(self) -> None:
        be = self.backend()
        if not (self.inst.is_service or be.is_running()):  # a service's address is known up front
            self.call_from_thread(self.notify, "Not running.", severity="warning")
            return
        url = be.url()
        if native_copy(url):
            self.call_from_thread(self.notify, f"Copied: {url}")
        else:  # no display (e.g. over ssh): OSC 52 reaches the local terminal if it supports it
            self.call_from_thread(self.copy_to_clipboard, url)
            self.call_from_thread(self.notify, url, title="Jupyter URL", timeout=15)

    def action_shell(self) -> None:
        try:
            be = self.backend()
            argv, env, cwd = be.shell()
            with self.suspend():
                print(f"\n── geodatalab shell: {self.current} ({be.label()}) ── "
                      f"type 'exit' (or Ctrl-D) to return to gdl ──\n", flush=True)
                subprocess.call(argv, env=env, cwd=cwd)
            self.notify(f"Back from the shell of '{self.current}'.")
        except GdlError as e:
            self.notify(str(e), severity="error")
        except Exception as e:  # e.g. suspend not supported in this terminal
            self.notify(f"Shell unavailable here: {e}", severity="error")

    async def action_quit(self) -> None:
        self.stop_following()  # the follow thread would otherwise keep the app from exiting
        self.exit()

    def on_unmount(self) -> None:
        self.stop_following()

    def stop_following(self) -> None:
        if self.follow_stop:
            self.follow_stop.set()
            self.follow_stop = None

    def action_follow(self) -> None:
        self.query_one("#c-log", Collapsible).collapsed = False
        self.query_one("#tabs", TabbedContent).active = "tab-monitor"
        self.follow_logs()
        self.call_after_refresh(self.query_one("#c-log").scroll_visible)

    @on(Collapsible.Expanded, "#c-log")
    @on(Collapsible.Collapsed, "#c-log")
    def log_toggled(self) -> None:
        self.follow_logs()

    def follow_logs(self) -> None:
        """(Re)start following the selected instance's log — only while the Monitor tab
        is open with its Log panel expanded."""
        self.stop_following()
        view = self.query_one("#logs", RichLog)
        view.clear()
        if self.query_one("#tabs", TabbedContent).active != "tab-monitor" or \
                self.query_one("#c-log", Collapsible).collapsed:
            return
        if self.current not in self.names():
            self.query_one("#logs-head", Static).update("No instance yet.")
            return
        self.query_one("#logs-head", Static).update(
            Text.assemble("Workbench log of ", (self.current, "bold"), " · live while this panel is open"))
        self.follow_stop = threading.Event()
        self._following = self.current
        self.follow(self.backend(), self.follow_stop)

    @work(thread=True, group="logs")
    def follow(self, be: Backend, stop: threading.Event) -> None:
        def out(line: str) -> None:
            if not stop.is_set():  # a newer follow may have taken over
                self.call_from_thread(self.query_one("#logs", RichLog).write, Text(line))
        try:
            be.logs(out, stop)
        except GdlError as e:
            out(str(e))

    # ── instances ──────────────────────────────────────────────────────────────

    def action_new(self) -> None:
        def create(answer):
            if not answer:
                return
            name = answer["name"]
            try:
                if answer.get("recipe"):
                    inst = import_recipe(self.settings, answer["recipe"], name, answer["workspace"],
                                         answer["data"])
                    self.current = inst.name
                    self.notify(f"Created '{name}' from the recipe" + (f" on port {inst.port}." if inst.needs_port else ".")
                                + (" Building its env …" if answer.get("build", True) else " Build it with b."))
                    self.show_instance()
                    self.refresh_states()
                    if answer.get("build", True):
                        self.action_build()
                    return
                inst = self.settings.new_instance(name, answer["template"], answer["variant"])
                if not inst.is_service:
                    inst = self.settings.update(inst, backend=answer["backend"], profile=answer["profile"],
                                                frontend=answer.get("frontend") or default_frontend(answer["profile"]),
                                                workspace=answer["workspace"])
                self.current = inst.name
                building = not inst.is_service and answer.get("build")
                what = f"{inst.template} service" if inst.is_service else "workbench"
                hint = ("Start it with s." if inst.is_service else "Building it …" if building
                        else "Build it with b, then start with s.")
                self.notify(f"Created {what} '{name}'" + (f" on port {inst.port}" if inst.needs_port else "") + f". {hint}")
                self.show_instance()
                self.refresh_states()
                if building:
                    self.action_build()
            except GdlError as e:
                self.notify(str(e), severity="error")
        names = self.names()
        self.push_screen(Wizard(taken=names, suggested="" if names else "default"), create)

    @work(thread=True, exclusive=True, group="op")
    def action_delete(self) -> None:
        name = self.current
        if name not in self.names():
            return
        if backend_for(self.settings, self.inst).is_running():
            self.call_from_thread(self.notify, f"'{name}' is running. Stop it first.", severity="error")
            return
        items, kept = instance_files(self.settings, self.inst)
        note = "The other instances keep their current settings." if name == "default" else ""
        self.call_from_thread(self.push_screen, DeleteDialog(name, items, kept, note),
                              lambda keep: keep is not None and self.delete(name, keep))

    @work(thread=True, exclusive=True, group="op")
    def delete(self, name: str, keep_files: bool) -> None:
        out = lambda line: self.call_from_thread(self.say, line)  # noqa: E731
        self.call_from_thread(self.say, f"▶ Delete instance  [{name}]", "bold cyan")
        try:
            delete_instance(self.settings, name, out, keep_files=keep_files)
        except GdlError as e:
            self.call_from_thread(self.say, str(e), "bold red")
            self.call_from_thread(self.notify, str(e).splitlines()[0], severity="error")
            return
        names = self.names()
        self.current = names[0] if names else "default"
        self.call_from_thread(self.say, f"✔ Deleted '{name}'" + (" (files kept)" if keep_files else ""),
                              "bold green")
        self.call_from_thread(self.notify, f"Deleted instance '{name}'.")
        self.call_from_thread(self.show_instance)
        self.call_from_thread(self.refresh_states)

    # ── settings & data ────────────────────────────────────────────────────────

    def form_values(self) -> dict:
        """The Settings form as instance values (raises ValueError for a bad port)."""
        i = self.inst
        common = ("shm_size", "memory", "memory_reserve", "cpus")
        if i.is_service:
            values = {k: self.query_one(f"#f-{k}", Input).value.strip() for k in ("image", *common)}
            env = {}
            for pair in self.query_one("#f-env", Input).value.split(";"):
                k, sep, v = pair.strip().partition("=")
                if k and sep:
                    env[k.strip()] = v.strip()
            values["env"], values["backend"], values["workspace"] = env, i.backend, i.workspace
        else:
            values = {k: self.query_one(f"#f-{k}", Select).value for k in ("backend", "profile", "frontend", "app_profile")}
            values |= {k: self.query_one(f"#f-{k}", Input).value.strip()
                       for k in ("workspace", "open", "image_tag", *common)}
        port = self.query_one("#f-port", Input)
        values["port"] = int(port.value) if port.display or port.value.strip() else 0
        values["workspace"] = str(Path(values["workspace"]).expanduser()) if values["workspace"] else ""
        return values

    def unsaved(self) -> list[str]:
        """Settings fields that differ from what's saved (typed, Save not pressed)."""
        if self.current not in self.names():
            return []
        try:
            values = self.form_values()
        except ValueError:
            return ["port"]
        i = self.inst
        return [k for k, v in values.items() if v != getattr(i, k)]

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        i = self.inst
        try:
            values = self.form_values()
        except ValueError:
            self.notify("Port must be a number.", severity="error")
            return
        running = self.backend().is_running()
        if running and values["backend"] != i.backend:
            self.notify("Stop the instance before switching backend.", severity="error")
            return
        switched = values["backend"] != i.backend
        inst = self.settings.update(i, **values)
        try:
            built = backend_for(self.settings, inst).installed()
        except GdlError:  # e.g. no container runtime
            built = False
        if switched and not built:
            what = "image" if inst.backend == "container" else "environment"
            self.notify(f"Backend is now {inst.backend}. Build (b) its {what} before Start.", timeout=8)
        else:
            self.notify("Saved." + ("  Restart (r) to apply." if running else ""))
        self.refresh_states()

    # ── GDL Settings (gdl itself, not an instance) ──────────────────────────────

    def show_gdl_settings(self) -> None:
        loc = Pixi.location()
        self.query_one("#g-location", Select).value = {"": "checkout", "cache": "cache"}.get(loc, "folder")
        self.query_one("#g-folder", Input).value = loc if loc not in ("", "cache") else ""
        self.query_one("#g-runtime", Select).value = self.settings.gdl.get("runtime", "")
        self.query_one("#g-theme", Select).value = self.theme
        self.gdl_folder_visibility()
        self.gdl_where()

    @work(thread=True, exclusive=True, group="gdl-where")
    def gdl_where(self) -> None:
        where = f"Now: {Pixi.envs_dir()}"  # asks pixi (a fraction of a second)
        self.call_from_thread(self.query_one("#g-where", Static).update, Text(where))

    def frontend_choices(self, profile: str, value: str) -> None:
        """Offer only the front ends this profile has packages for."""
        sel = self.query_one("#f-frontend", Select)
        allowed = instance_frontends(dataclasses.replace(self.inst, profile=profile)) \
            if self.current in self.names() else profile_frontends(profile)
        sel.set_options([(f"{k}  —  {FRONTENDS[k]}", k) for k in allowed])
        sel.value = value if value in allowed else allowed[0]
        self.port_visibility()

    @on(Select.Changed, "#f-frontend")
    def port_visibility(self) -> None:
        """No front end, nothing listening: no port to set (services always have one)."""
        if self.current not in self.names():
            return
        fe = self.query_one("#f-frontend", Select).value
        show = self.inst.is_service or fe not in ("none", Select.BLANK)
        self.query_one("#l-port").display = self.query_one("#f-port").display = show
        port = self.query_one("#f-port", Input)
        if show and port.value.strip() in ("", "0"):  # just got a front end: suggest a free port
            port.value = str(self.settings.free_port(exclude=self.current))

    CONTAINER_ONLY = ("image_tag", "shm_size", "memory", "memory_reserve", "cpus")

    def container_fields(self, backend: str) -> None:
        """Image tag and container limits mean nothing to a pixi env: greyed out there."""
        off = backend != "container"
        for k in self.CONTAINER_ONLY:
            self.query_one(f"#f-{k}", Input).disabled = off
        self.query_one("#limits", Collapsible).title = "Container limits" + ("  (container only)" if off else "")

    @on(Select.Changed, "#f-backend")
    def backend_changed(self) -> None:
        be = self.query_one("#f-backend", Select).value
        if be != Select.BLANK and self.current in self.names() and not self.inst.is_service:
            self.container_fields(str(be))

    @on(Select.Changed, "#f-profile")
    def profile_changed(self) -> None:
        # the Select's current value, not the event's: a queued event can be stale
        # (e.g. the initial value, handled after show_instance filled in the instance)
        profile = self.query_one("#f-profile", Select).value
        if profile != Select.BLANK:
            self.frontend_choices(str(profile), self.query_one("#f-frontend", Select).value)

    @on(Select.Changed, "#g-location")
    def gdl_folder_visibility(self) -> None:
        custom = self.query_one("#g-location", Select).value == "folder"
        self.query_one("#g-folder-label").display = custom
        self.query_one("#g-folder").display = custom

    @on(Button.Pressed, "#g-save")
    def save_gdl_settings(self) -> None:
        choice = self.query_one("#g-location", Select).value
        location = {"checkout": "", "cache": "cache"}.get(choice) if choice != "folder" else \
            self.query_one("#g-folder", Input).value.strip()
        if choice == "folder" and not location:
            self.notify("Enter a folder for the pixi environments.", severity="error")
            return
        runtime = self.query_one("#g-runtime", Select).value
        theme = self.query_one("#g-theme", Select).value
        if location != Pixi.location():
            try:
                Pixi.set_location(self.settings, location, self.say)
            except GdlError as e:
                self.notify(str(e), severity="error", timeout=10)
                self.show_gdl_settings()
                return
            self.query_one("#tabs", TabbedContent).active = "tab-activity"
        if runtime != self.settings.gdl.get("runtime", ""):
            reset_runtime()
        self.settings.set_gdl(runtime=runtime, theme=theme)
        self.theme = theme
        self.show_gdl_settings()
        self.refresh_states()
        self.notify("Saved.")

    def selected_data(self) -> DataDir | None:
        table = self.query_one("#data", DataTable)
        if not table.row_count:
            return None
        key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        return next((d for d in self.inst.data if d.name == key), None)

    def save_data(self, data: list[DataDir], **extra) -> None:
        self.settings.update(self.inst, data=data, **extra)
        self.show_instance()
        if self.backend().is_running():
            self.notify("Restart (r) to apply.")

    @on(Button.Pressed, "#d-add")
    def data_add(self) -> None:
        name = self.query_one("#d-name", Input).value.strip()
        path = self.query_one("#d-path", Input).value.strip()
        try:
            check_data_name(name, self.inst.data)
        except GdlError as e:
            self.notify(str(e), severity="error")
            return
        if not path:
            self.notify("Enter a folder path.", severity="error")
            return
        path = str(Path(path).expanduser().resolve())
        if not Path(path).is_dir():
            self.notify(f"Folder does not exist (yet): {path}", severity="warning")
        ro = self.query_one("#d-ro", Checkbox).value
        self.save_data([*self.inst.data, DataDir(name, path, ro)])
        for w in ("#d-name", "#d-path"):
            self.query_one(w, Input).value = ""

    @on(Button.Pressed, "#d-rm")
    def data_rm(self) -> None:
        d = self.selected_data()
        if d:
            opens = "" if self.inst.open == f"data/{d.name}" else self.inst.open
            self.save_data([x for x in self.inst.data if x.name != d.name], open=opens)

    @on(Button.Pressed, "#d-toggle")
    def data_toggle(self) -> None:
        d = self.selected_data()
        if d:
            self.save_data([DataDir(x.name, x.path, not x.ro if x.name == d.name else x.ro)
                            for x in self.inst.data])

    @on(Button.Pressed, "#d-open")
    def data_open(self) -> None:
        d = self.selected_data()
        if d:
            self.save_data(self.inst.data, open=f"data/{d.name}")
            self.notify(f"Jupyter opens in data/{d.name}")
