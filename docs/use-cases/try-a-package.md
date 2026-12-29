# Try a package without fear

You want a new library, or the newest QGIS, but the project works today and you'd like it to keep working.

**You'll use:** Packages · History · Undo.

## 1. Add it

Settings → **Packages** → *Search…* (part of the name is enough) or type it under *Extra packages* → **Apply…**. The environment is solved again for this workbench only, keeping the versions it had where it can.

![Settings → Packages](../images/shots/settings-packages.webp)

## 2. See what moved

History gets an entry with every package that came, went or changed version:

```
+ duckdb-cli 2.0.1
+ libduckdb 2.0.1
~ libstdcxx 15.1.0 → 15.2.0
```

## 3. Don't like it? Undo

Highlight the entry (it has **↶**) → **Undo…** shows what it would put back → yes. The undo is in History too, so you can redo it.

![History with an undoable change](../images/shots/history.webp)

From a terminal: `gdl history`, `gdl undo ID`.
