# Park a project, come back next year

A thesis chapter, a report for a client, a paper under review: you stop now and come back in six months, and it has to run the same.

**You'll use:** the workbench's lock · a snapshot with a note · a recipe file.

## Before you stop

1. **History → Snapshot now**, note "submitted version".
2. Overview → **Export recipe…**, keep `<name>.gdlenv.toml` with the project (in git, next to the code).

![History with a snapshot](../images/shots/history.webp)

## When you come back

- **Same machine:** just **s**. Nothing changed: the workbench's lock is its own and nothing updates behind your back.
- **Updated since and something broke:** History → the snapshot → **Restore…**.
- **Another machine, or a reinstalled one:** **n** → *From a recipe file* → the same environment, down to the file checksums.

## What isn't locked

Python and conda packages are exact. The container's Debian layer follows Debian's updates, CRAN packages and DuckDB extensions are current at build time, and anything you `pip install`ed by hand isn't recorded (a snapshot tells you which). See [Reproducibility](../guide/reproducibility.md).
