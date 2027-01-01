# The window in Unity

Open it with **Tools > UltEvents > Compiler**. Choose a script with **Browse** or drop a file on the window. You can also right-click a script in the project: **Open in ultc**.

## Fields

| Field | What for |
|---|---|
| **Script** | A file `.ult`, `.py`, `.js`, `.cs` or `.rs`. **New** creates a sample. |
| **Prefab** | Where to write. If empty, the prefab from the `prefab` line of the script, or else the selected object. |
| **Compile on save** | Compile each time the script is saved. Works for scripts inside `Assets`. |
| **Optimization** | The [optimization level](speed#levels). Usually there is no need to change it. |
| Names from `expose` | The settings of the script. They are changed here and not written into the script. |
| **Tools** | The paths of `python.exe` and `ultc.py`, if they were not found. |

All this is remembered for each script separately, in its `.meta` file.

## Buttons

- **Compile and apply** checks the script and writes the result into the prefab.
- **Compile** only checks.
- **Edit** opens the script in your editor.

Compiling runs in the background, Unity does not freeze.

## Three views

- **Source** shows the script and the number of calls of each line.
- **Calls** shows the calls themselves.
- **Cost** shows the price of each event. "At most" assumes that every branch runs, and a plus marks a loop.

A double click on a line opens it in the editor. So does a click on a mistake.

## The rest of the menu

| Item | What it does |
|---|---|
| **Apply Plan...** | Writes a plan made on the [command line](cli) |
| **Re-apply Last Plan** | The same with the last plan, `Ctrl+Shift+U` |
| **Validate Selected Bindings** | Checks all UltEvents of the selected object: do the methods exist |

## From your own editor script

If you build your mod with one button, a plan can be applied from C#:

```=

Check `BrokenBindings`: it lists calls whose method was not found in the project. Such a call does nothing in the game.
