# Daedalus plugins

A plugin is Python that runs inside Daedalus. It can add:

- menu commands and ribbon buttons
- features
- file importers and exporters
- DIMS reports
- tools that Icarus, Claude Desktop and the connected AI apps can call
- handlers for events

## Quick start

```
python -m daedalus --new-plugin "Shop helper"
```

Or use Tools ▸ Plugins ▸ New plugin… in the app.

Either way you get `Documents/Daedalus/plugins/shop_helper/__init__.py`, a working example. Edit it, then restart Daedalus.

## Where plugins are found

| Where | What |
|---|---|
| `Documents/Daedalus/plugins/<name>.py` | a single file |
| `Documents/Daedalus/plugins/<name>/__init__.py` | a package (it can hold other modules and data) |
| a pip package | declares an entry point in the group `daedalus.plugins` |

The entry point for a pip package goes in its `pyproject.toml`:

```toml
[project.entry-points."daedalus.plugins"]
shop_helper = "shop_helper"          # or "shop_helper.plugin:main"
```

Setting `DAEDALUS_PLUGINS` points Daedalus at another folder.

To start Daedalus without any plugins, run `python -m daedalus --no-plugins`.

## The plugin module

```python
NAME = "Shop helper"            # optional — defaults to the file / folder name
VERSION = "1.0"
DESCRIPTION = "One line about it"
AUTHOR = "You"

def register(api):              # required: called once at start-up
    ...

def unregister():               # optional: called when it's turned off
    ...
```

## `api`

| Call | What it does |
|---|---|
| `api.add_action(label, fn, menu="Tools/My plugin", shortcut="", where="any", ribbon=False, tip="")` | A command. `fn(window)`. `menu` is a path of submenus. `where` is `any`, `3d` or `dims`. With `ribbon=True` the command is also a button on the **Plugins** ribbon tab. |
| `api.add_ribbon_button(label, fn, tip="")` | Shortcut for a 3D-workspace ribbon button. |
| `api.add_feature(cls)` | A `Feature` subclass (see below). It gets an `add_<TYPE>` tool for Icarus and saves with the part. |
| `api.add_importer(".ext", fn, label="")` | `fn(path)` returns an `ImportResult`, or the path of a STEP / IGES / BREP / STL file to import instead. |
| `api.add_exporter(".ext", fn, label="")` | `fn(doc, path, options)` writes the file. File ▸ Export and `export_file` then accept that extension. |
| `api.add_dims_report(title, fn)` | `fn(inv)` returns `{"headers": [...], "rows": [[...]]}` or HTML. The report appears under Tools ▸ DIMS reports. |
| `api.add_tool(name, description, fn, schema=None, scope="both")` | An AI tool. `fn(args, ctx)` returns a str, dict or list. `ctx` is `{"doc", "inv", "store"}`. `scope` is `model`, `dims` or `both`. Names are `lower_snake_case` and can't clash with Daedalus's own tools. |
| `api.on(event, fn)` | An event handler (see Events). Handlers get keyword arguments; take `**_` to stay compatible. |
| `api.get(key, default)` / `api.set(key, value)` | The plugin's own settings, kept per user. |
| `api.folder` | A folder for the plugin's files: `Documents/Daedalus/plugin-data/<key>`. |
| `api.log(msg)` | Writes to the plugin log (Tools ▸ Plugins ▸ Log). |
| `api.version` | The Daedalus version. |

### Events

| Event | Arguments |
|---|---|
| `startup` / `shutdown` | `window` |
| `open` / `save` / `export` | `doc`, `path` |
| `check_in` | `doc`, `path`, `version`, `entry` |
| `release` | `path`, `version`, `letter`, `entry` |
| `stock_change` | `inv`, `part`, `mode` (`usage` or `receiving`), `qty`, `transaction` |
| `order_placed` | `inv`, `order` |
| `order_received` | `inv`, `order`, `qty` |
| `po_created` | `po`, `path` |
| `gcode_sent` | `machine`, `program` |

A handler that raises is logged; it never stops the save, check-in or export.

### A feature

```python
from daedalus.core.features import Feature, Param

class Peg(Feature):
    TYPE = "peg"                      # unique, lower_snake_case
    LABEL = "Peg"
    DESCRIPTION = "A round peg on the top face"
    PARAMS = [Param("d", "float", 4.0, "Diameter (mm)", minimum=0.1),
              Param("h", "float", 6.0, "Height (mm)", minimum=0.1)]

    def build(self, ctx):
        from build123d import Cylinder, Pos
        top = ctx.require_body().bounding_box().max.Z
        ctx.apply(Pos(0, 0, top + self.params["h"] / 2) * Cylinder(self.params["d"] / 2, self.params["h"]),
                  "join", self.name)              # "join" | "cut" | "intersect"

def register(api):
    api.add_feature(Peg)
```

A part that uses a plugin feature only rebuilds where that plugin is installed.

## Scripting without a plugin

- **Python console** (Tools ▸ Python console, Ctrl+Alt+P) has these names loaded:
  - `doc`: the open part
  - `dims`: the inventory
  - `store`: the inventory's store
  - `ui`: the window
  - `run(tool, args)`: any Icarus tool
  - `plugins` and `macros`

  Each command that changes the part is one undo step.
- **Macros** are under Tools ▸ Macros (3D workspace):
  - **Record macro** (Ctrl+Alt+R) writes everything you do to the part as Python, for example `doc.add("extrude", {...})`. That covers features, objects, layers, mates, materials and studies, whether they come from the ribbon, a dialog or Icarus.
  - **Run macro…** replays one as a single undo step.
  - **Macros…** lists them, opens one in your editor, or binds it to a key.
  - Macros are kept in `Documents/Daedalus/macros/`.

## Crash guard

- A plugin whose `register()` raises is turned off and keeps its error. Tools ▸ Plugins shows the error and has a **Turn on** button.
- If Daedalus closes while a plugin is starting, that plugin is turned off at the next start.

## Managing plugins

Tools ▸ Plugins… lets you:

- turn plugins on and off
- reload
- install from a `.py` file, a folder or a `.zip`
- install from pip (a package name, git URL or wheel)
- update (pip plugins)
- remove (deletes the files or pip-uninstalls)
- make a new plugin
- see the log
