# Workbenches

A workbench is one environment to work in: its own packages, folders, port and history. A service (PostGIS) sits in the same list. You can have as many as you like, side by side.

## Making one

**n** (or **+ New**) opens the wizard.

**1. What do you want?** A profile to work with data, a GUI app, a service, or a recipe file someone sent you. The right panel says what's in it, where it runs on this machine and roughly how much disk it takes.

![Step 1: what do you want](../images/shots/wizard-1.webp)

**2. How should it run?** pixi or a container, the front end (JupyterLab, marimo or none), and your workspace folder (it suggests `~/geodatalab-work`; any folder of yours will do, except inside `~/geodatalab`, where the program lives). What can't work here is labelled, with the reason.

![Step 2: how it runs](../images/shots/wizard-2.webp)

**3. A name.** It suggests one. *Build it now* is ticked, so it starts building straight away.

![Step 3: a name](../images/shots/wizard-3.webp)

## Rename, duplicate

On Overview: **Rename…** (**F2**) and **Duplicate…**. A duplicate gets the same settings and packages, a new port and its own environment. Renaming a pixi workbench rebuilds its environment under the new name (quick: the files come from pixi's cache).

## Delete

**d** deletes a workbench (or service) and its files: its environment or image, unless another one uses it too. Tick *Keep these files on disk* to only take it off the list. Your workspace and data folders are never touched.

![Deleting a workbench](../images/shots/delete.webp)
