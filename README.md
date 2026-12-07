# ultc — Expression Language Compiler for Unity UltEvents

[![CI](https://img.shields.io/badge/tests-53_passing-57C97A?style=flat-square)](#testing)
[![Python](https://img.shields.io/badge/python-3.8%2B-4EA1FF?style=flat-square)](#quick-start)
[![Unity](https://img.shields.io/badge/unity-2021.3%2B-22262C?style=flat-square)](#unity-editor-integration)
[![License: MIT](https://img.shields.io/badge/license-MIT-E6B450?style=flat-square)](LICENSE)

Write readable, type-checked logic in `.ult` files and compile it directly into **Unity UltEvents** persistent call graphs — zero C# runtime scripts required. Built for data-only Unity mods (BONELAB / Marrow SDK, LabFusion multiplayer vehicles, contraptions, turrets, and state machines).

---

## Why `ultc` exists

Unity's **UltEvents** cannot add two floats, store variables, compare numbers, branch with `if`/`elif`/`else`, or loop — yet all of those are mechanically expressible using `Vector3` boxing, `Transform.localPosition` storage, `LifeCycleEvents` latches, and `DelayedUltEventHolder` timers.

Wiring a 2,000-call flight model by hand in the Unity Inspector is miserable, fragile, and impossible to diff in Git. With `ultc`, you write clean code:

```ult
# 10 lines of .ult  -->  compiles to 101 verified UltEvents persistent calls
use plane ""                       UnityEngine.Rigidbody
use tf    ""                       UnityEngine.Transform
use col   "--- Center Of Lift ---" UnityEngine.Transform
use hud   "Cockpit/StatusTMP"      TMPro.TextMeshPro

const STALL_SPEED = 13.0
var speed = 0

event plane fixed:
    speed = plane.velocity.magnitude
    k     = clamp01((speed - 5) / (STALL_SPEED - 5))
    plane.AddForceAtPosition(k * scale(gravity() * -1.8, tf.up), col.position, Acceleration)

    if speed < STALL_SPEED:
        hud.text = fmt("<color=#F0655A>STALL {0:F1} m/s</color>", speed)
    else:
        hud.text = fmt("<color=#57C97A>CRUISE {0:F1} m/s</color>", speed)
```

---

## Architecture

```mermaid
flowchart LR
    A[".ult source"] --> B["ultc.py (v2.1)<br/>Lexer, Type Checker, CSE,<br/>Const Folding & Lowering"]
    B --> C["plan.json<br/>Path-based, GUID-free"]
    B --> D["ultsim.py<br/>Offline Simulator &<br/>--trace Debugger"]
    C --> E["UltEventCompiler.cs<br/>Rebuilds __ultc/, Clears &<br/>Writes PersistentCalls"]
    E --> F["ValidateBindings()<br/>GetMethodSafe() Audit"]
    F --> G["Unity Prefab<br/>0 Broken Bindings"]
```

---

## Key Features

- **Real language ergonomics:** `const`, `def` inline macros, `var` / `vec` / `flag` persistent state, `if` / `elif` / `else` (level-triggered), `when` / `else` (edge-triggered), `while`, `repeat`, `timer`, dynamic `vec3(x, y, z)` / `vec2(x, y)`, `+=` / `-=` via single-call `Transform.Translate`, and quote-aware `#` comments (TMP `<color=#HEX>` tags work natively).
- **Automatic optimization:** Float-in-`Vector3.y` boxing, pure-call Common Subexpression Elimination (CSE) with write invalidation, compile-time scalar/vector/math/boolean constant folding, and boxed-Y reuse inside `vec3(x, y, z)`.
- **Battle-tested safety checks:**
  - Rejects duplicate event blocks targeting the same `(target, component, field)`.
  - Blocks IL2CPP-stripped methods (auto-lowering `movetoangle()` to `DeltaAngle + Clamp`).
  - Checks `Transform` vs `GameObject` method ownership and `SetParent` argument types.
  - Built-in `--stats` cost/hotspot profiler and `--require-prefab` / `--strict` CI flags.
- **Offline simulator (`ultsim.py`):** Execute `.ult` or `.json` plans without launching Unity, inspect step-by-step `--trace` logs, and mock Unity/LabFusion methods (such as testing `RPCBool.SetValue` across networked, offline, Purgatory, and vanilla modes).
- **Unity Editor tooling (`unity/Editor/`):**
  - **Tools ▸ UltEvents ▸ Compiler** window with **Graph**, **Source**, **Stats**, and **Log** tabs, drag-and-drop `.ult` loading, and `Ctrl+Shift+U` quick re-apply.
  - Post-apply **`PersistentCall.GetMethodSafe()` binding validator** catching method typos immediately inside Unity (`ApplyPlan(planPath, throwOnError: true, validateBindings: true)`).
- **VS Code / Cursor / Antigravity extension:** Ready-to-install TextMate grammar in [`editors/vscode/`](editors/vscode/).
- **Zero external dependencies:** Pure Python 3.8+ standard library.

---

## Quick Start

### 1. Run standalone (no install needed)

```bash
# Inspect compiled graph + cost report
python ultc.py examples/plane.ult --dump
python ultc.py examples/turret_tracking.ult --check --stats

# Compile a prefab-bound plan
python ultc.py examples/fusion_rpc_switch.ult -p Assets/MyMod/Switch.prefab -o switch.json

# Simulate offline with live call trace
python ultsim.py examples/turret_tracking.ult --block logic:_FixedUpdateEvent --steps 2 --trace
```

### 2. Optional `pip` CLI install

```bash
pip install -e .
ultc examples/plane.ult --check --stats
ultsim --selftest
```

### 3. Unity Editor integration

1. Copy [`unity/Editor/UltEventCompiler.cs`](unity/Editor/UltEventCompiler.cs) and [`unity/Editor/UltcWindow.cs`](unity/Editor/UltcWindow.cs) into `Assets/Editor/`.
2. Place [`ultc.py`](ultc.py) inside `Assets/Editor/ultc/ultc.py` (or anywhere in the project).
3. Open **Tools ▸ UltEvents ▸ Compiler**, pick your `.ult` file and target prefab, and click **Compile & Apply**.

For automated Unity builder scripts:

```csharp
var result = UltEventCompiler.ApplyPlan(planPath, throwOnError: true, validateBindings: true);
if (result.BrokenBindings.Count > 0)
    throw new Exception("Broken UltEvents bindings: " + string.Join(", ", result.BrokenBindings));
```

---

## Repository Structure

```text
ultc/
├── ultc.py                         # Single-file compiler (v2.1.0, zero deps)
├── ultsim.py                       # Offline UltEvents simulator & debugger
├── pyproject.toml                  # Optional pip install (exposes `ultc` & `ultsim`)
├── unity/Editor/
│   ├── UltEventCompiler.cs         # Plan applier + post-apply GetMethodSafe() validator
│   └── UltcWindow.cs               # Unity Editor GUI (Graph / Source / Stats / Log)
├── editors/vscode/                 # VS Code / Cursor / Antigravity .ult syntax extension
├── docs/
│   ├── language.md                 # Complete language specification & lowering guide
│   └── toolchain.md                # CLI flags, simulator API, Unity setup & troubleshooting
├── examples/
│   ├── plane.ult                   # Complete 9-block, 101-call aircraft flight model
│   ├── fusion_rpc_switch.ult       # LabFusion v1.14+ 4-mode RPCBool + Poolee respawn reset
│   └── turret_tracking.ult         # Auto-tracking turret (movetoangle, vec3, elif, timers)
└── tests/
    └── test_ultc.py                # Unit & integration test suite
```

---

## Testing

```bash
python -m unittest discover -s tests -v
python ultsim.py --selftest
```

Both suites run automatically on Ubuntu and Windows across Python 3.11–3.13 via [GitHub Actions](.github/workflows/ci.yml).

---

## Documentation

- **[Language Reference](docs/language.md)** — syntax, types, declarations, lowering rules, scope, and cost model
- **[Toolchain Guide](docs/toolchain.md)** — CLI flags, `ultsim` mocking, Unity window, automated builds, and troubleshooting

## License

[MIT](LICENSE)
