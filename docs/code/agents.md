# Scripts and agents

**For scripts and coding agents** (Claude Code, Cursor, …), add `--json` to `list`, `status`, `url`, `info`, `monitor` and `exec` and you get data instead of text. Errors come back as `{"error": …}`, and `exec --timeout S` stops a command that hangs. [AGENTS.md](https://github.com/ulmi/geodatalab/blob/main/AGENTS.md) (also at the end of this page on the website) has the shapes and the house rules (data folders are input, never delete anything, ask before changing an environment).

```bash
gdl list --json                                   # every workbench and its state
gdl -w forestry info --json                       # packages, data folders, services, last build
gdl -w forestry exec --json --timeout 600 -- python chm.py   # {exit_code, stdout, stderr, seconds, ...}
```

`pixi.toml` comes from the same profiles as the image, so you can skip the manager altogether: `pixi run -e lab jupyter lab`.

A walkthrough: [Let a coding agent do the analysis](../use-cases/agent.md).

---

[](https://raw.githubusercontent.com/ulmi/geodatalab/main/AGENTS.md ':include')
