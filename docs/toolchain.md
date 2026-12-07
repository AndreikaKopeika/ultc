# `ultc` Toolchain Guide

`ultc` splits cleanly into four zero-dependency components:

| Component | Runs in | Role |
|---|---|---|
| `ultc.py` | Python 3.8+ (anywhere) | Compiles `.ult` source into a portable JSON build plan |
| `ultsim.py` | Python 3.8+ (anywhere) | Executes plans (or `.ult` files) offline to verify behaviour |
| `unity/Editor/UltEventCompiler.cs` | Unity Editor (`Assets/Editor/`) | Applies plans to prefabs/scene objects & validates bindings |
| `unity/Editor/UltcWindow.cs` | Unity Editor (`Assets/Editor/`) | Interactive compiler window with Graph, Source, Stats & Log tabs |

Plans reference targets strictly by **hierarchy path and component type name**, never by Unity
file GUIDs — moving objects or rebuilding meshes only requires re-applying the plan.

## Installation

### 1. Python CLI (optional `pip` install)

```bash
pip install -e .
ultc --version
ultsim --selftest
```

Or run `python ultc.py` / `python ultsim.py` directly with **zero external packages**.

### 2. Unity Editor integration

1. Copy `unity/Editor/UltEventCompiler.cs` and `unity/Editor/UltcWindow.cs` into your Unity
   project's `Assets/Editor/`.
2. Copy `ultc.py` into `Assets/Editor/ultc/ultc.py` (or anywhere in the project — `UltcWindow`
   auto-detects it).
3. Open **Tools ▸ UltEvents ▸ Compiler** in Unity.

### 3. VS Code / Cursor / Antigravity syntax highlighting

Copy or symlink `editors/vscode/` into your extensions directory:
- Windows: `%USERPROFILE%\.vscode\extensions\ultc-lang`
- macOS / Linux: `~/.vscode/extensions/ultc-lang`

Reload the editor and any `.ult` file gets full syntax highlighting, comment toggling (`#`),
and bracket auto-closing.

## Command line (`ultc`)

```bash
# Inspect generated call graph without writing anything
python ultc.py examples/plane.ult --dump

# Compile to a prefab-bound JSON plan (recommended!)
python ultc.py logic.ult -p Assets/MyMod/MyVehicle.prefab -o logic.json

# Validate syntax, types, and cost hotspots in CI / pre-commit
python ultc.py logic.ult --check --stats --strict

# Fail loudly if -p <prefab> is forgotten in an automated build script
python ultc.py logic.ult -p Assets/MyMod/MyVehicle.prefab --require-prefab --quiet
```

### Flags

| Flag | Effect |
|---|---|
| `-p, --prefab <path>` | Unity asset path recorded in the JSON plan (`Assets/.../Foo.prefab`) |
| `-o, --out <path>` | Output JSON path (defaults to `<source>.json`) |
| `--dump` | Print the compiled call graph to stdout; write no files |
| `--check` | Compile & validate only; write no files |
| `--stats` | Print per-block call count table, FixedUpdate/Update totals & object breakdown |
| `--warnings` | Show unused-variable and `&&`/`||` hotspot warnings |
| `--strict` | Fail with exit code 1 if any warnings are emitted |
| `--require-prefab` | Fail with exit code 1 if `-p` is omitted when emitting a plan |
| `--quiet` | Print only errors and the one-line summary |

## Offline simulator (`ultsim`)

Run the built-in 28-behaviour test suite:

```bash
python ultsim.py --selftest
```

Simulate any `.ult` file or compiled `.json` plan directly with step-by-step call tracing:

```bash
python ultsim.py examples/turret_tracking.ult --block logic:_FixedUpdateEvent --steps 3 --trace
```

Or drive it from Python unit tests with custom mocks (e.g. simulating LabFusion's 4 modes for
`RPCBool.SetValue`):

```python
import ultc, ultsim

plan = ultc.Compiler().compile(open("examples/fusion_rpc_switch.ult").read(), "")
sim = ultsim.Sim(plan)
sim.mock("rpcPower", "SetValue", False)  # simulate offline / Purgatory
sim.fire("reqToggle", "_Event")
assert sim.flag("powerOn") is True
```

## Unity Editor window & automated builders

### Interactive workflow

Open **Tools ▸ UltEvents ▸ Compiler**:
- Drag a `.ult` file onto the window (or click **Browse** / **New**).
- Assign the target **Prefab** (leave blank to apply to the currently selected scene object).
- Click **Compile & Apply** to compile, rebuild `__ultc/`, write every event block cleanly, and
  automatically verify every `PersistentCall.GetMethodSafe()` binding.
- Inspect the **Graph**, **Source**, **Stats**, and **Log** tabs.
- Press **`Ctrl+Shift+U`** anywhere in Unity to re-apply the last plan.
- Use **Tools ▸ UltEvents ▸ Validate Selected Bindings** to audit UltEvents bindings on any
  selected prefab or scene object.

### Calling from an automated C# builder script

Use `UltEventCompiler.ApplyPlan` with `throwOnError: true` so a missing `-p`, moved GameObject,
or broken method binding fails the build immediately instead of shipping a broken prefab:

```csharp
var res = UltEventCompiler.ApplyPlan(planPath, throwOnError: true, validateBindings: true);
if (res.BrokenBindings.Count > 0)
    throw new Exception("Broken UltEvent bindings: " + string.Join("; ", res.BrokenBindings));
```

## Troubleshooting

- **"plan has no prefab path"** — pass `-p Assets/.../My.prefab` to `ultc.py` (and `--require-prefab`
  in build scripts). Without `-p`, `ApplyPlan` falls back to `Selection.activeGameObject` and fails
  if nothing is selected.
- **Broken binding reported after apply** — `UltEventCompiler.ValidateBindings` checks
  `PersistentCall.GetMethodSafe()` against Unity's loaded assemblies. Check spelling, ensure
  you are accessing a property (not a C# field), and verify the component declared in `use`
  actually owns that method.
- **Python not found on Windows** — the Microsoft Store `python` stub can exit silently; point
  **Tooling ▸ Python** directly at your real `python.exe`.
- **Branch never fires again** — check whether you wrote `when` (edge-triggered, fires once on
  change) when you meant `if` (level-triggered, fires every evaluation).
