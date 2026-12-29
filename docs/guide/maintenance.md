# Free space and updates

GDL Tools holds what looks after geodatalab itself.

![GDL Tools](../images/shots/gdl-tools.webp)

## Free disk space

**k** lists what can go without affecting any workbench or service: pixi's download cache, environments and images nothing uses, leftovers of deleted ones, big logs. Sizes count only what would really be freed (files shared with pixi's cache are marked "up to"). You tick what goes. Workspace and data folders are never listed.

![Free disk space](../images/shots/cleaner.webp)

## Updating geodatalab

GDL Tools → *Check for updates*. Every 15 days, at start, gdl asks whether to check (nothing goes to the network unless you say yes; GDL Settings → *Updates* turns the question off). *Update…* pulls the new version (git, fast-forward only, so it refuses when you changed files here, and says which). Running workbenches keep going. It tells you which ones need a **Build** (a container whose image recipe changed) or a **Lock** (a pixi workbench whose profile changed: its env stays as it is until you do), and Overview keeps reminding you. Then gdl restarts itself. To go back, it prints the one `git reset` that does it. From the terminal: `gdl self-update [--check]`.

## GDL Settings

Where pixi puts environments (move them off a drive that can't run programs), Podman or Docker, desktop notifications for long jobs, how often to ask about updates, and the theme.

![GDL Settings](../images/shots/gdl-settings.webp)
