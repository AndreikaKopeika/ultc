[![ultc](docs/banner.png)](https://andreikakopeika.github.io/ultc/)

# ultc

**[Website](https://andreikakopeika.github.io/ultc/)** · [Quick start](https://andreikakopeika.github.io/ultc/start.html) · [Examples](https://andreikakopeika.github.io/ultc/examples.html) · [На русском](https://andreikakopeika.github.io/ultc/ru/)

BONELAB mods cannot contain C# code, but they can contain UltEvents: lists of method calls stored
in a prefab. ultc compiles a script into such lists. Nothing has to be installed in the game.

```ult
use body "" Rigidbody
use hud "Cockpit/Text" TextMeshPro

expose STALL = 13

event body fixed:
    speed = body.velocity.magnitude
    lift = clamp01((speed - 5) / (STALL - 5))
    body.AddForce(body.transform.up * lift * 9.81, Acceleration)
    if speed < STALL:
        hud.text = f"STALL {speed:F1} m/s"
    else:
        hud.text = f"{speed:F1} m/s"
```

You can write in ultc's own language, or in Python, JavaScript, C# or Rust:

| Language | File | Example |
|---|---|---|
| ultc | `.ult` | [turret.ult](examples/languages/turret.ult) |
| Python | `.py` | [turret.py](examples/languages/turret.py) |
| JavaScript | `.js` | [turret.js](examples/languages/turret.js) |
| C# | `.cs` | [Turret.cs](examples/languages/Turret.cs) |
| Rust | `.rs` | [turret.rs](examples/languages/turret.rs) |

These are the same program five times. What each language can do here is in
[docs/languages.md](docs/languages.md).

## Start

You need Python 3.11 or newer. There are no other dependencies.

1. [Download ultc](https://github.com/AndreikaKopeika/ultc/archive/refs/heads/main.zip) and unpack it. Copy `ultc.py` and the folder `ultc` into `Assets/Editor/ultc/` of your Unity project, and the
   three files of `unity/Editor/` into `Assets/Editor/`.
2. Open **Tools > UltEvents > Compiler**, choose a script and a prefab.
3. Press **Compile and apply**.

"Compile on save" in the same window does this again each time the script changes.

Without Unity:

```bash
python ultc.py examples/plane.ult --check       # only look for mistakes
python ultc.py examples/plane.ult --stats       # how many calls every event makes
python ultsim.py examples/turret_tracking.ult --steps 5 --trace     # run it here
```

For VS Code, copy `editors/vscode` to `%USERPROFILE%\.vscode\extensions\ultc`. It marks mistakes
while you type in all five languages and completes names in `.ult` files. For completion in the
other languages see [docs/languages.md](docs/languages.md#completion).

## What to expect

- Names and argument types are checked against a list of the methods the game has. Mistakes are
  reported with their line, all at once.
- The cost of a script is the number of calls it makes, because each goes through reflection.
  `--stats` and the Unity window show it per event and per line. The compiler looks for the form with
  the fewest calls; [how much it may do](docs/language.md#optimization) is set with `-O`.
- Applying a script deletes and rebuilds the object `__ultc` of the prefab and replaces the events
  the script declares. Other events stay.
- Types that BONELAB forbids in mods (files, network, processes, `Application`) are refused.

## Documentation

The [website](https://andreikakopeika.github.io/ultc/) explains everything from the first lamp to a turret, with examples to copy.
The short reference is here:

- [docs/language.md](docs/language.md): the ultc language
- [docs/languages.md](docs/languages.md): Python, JavaScript, C# and Rust
- [docs/toolchain.md](docs/toolchain.md): command line, simulator, Unity, tests

## Working on ultc

| Folder | What is in it |
|---|---|
| `ultc/` | the compiler, the optimizer and the simulator |
| `ultc/languages/` | Python, JavaScript, C# and Rust |
| `unity/Editor/` | the window in Unity and the part that writes into the prefab |
| `editors/vscode/` | the extension for VS Code |
| `site/` | the website; `python site/build.py` writes it to `site/out` |
| `tests/` | `python -m unittest discover -s tests` |

If a script does not do what it should, [open an issue](https://github.com/AndreikaKopeika/ultc/issues/new/choose)
with the script.

License: [MIT](LICENSE)
