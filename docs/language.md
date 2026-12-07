# The `ultc` Language Reference (v2.1)

A small expression language that compiles directly to Unity **UltEvents** persistent calls.
UltEvents has no float addition, no variables, no comparisons, no branches, and no loops — all
of which are expressible, awkwardly, and `ultc` automates the lowering while optimizing away
unnecessary calls.

See [toolchain.md](toolchain.md) for CLI flags, the Unity Editor window, binding validation, and
the offline simulator (`ultsim`).

## Contents
- [Mental model](#mental-model)
- [Lexical structure](#lexical-structure)
- [Types](#types)
- [Declarations](#declarations)
- [Event blocks & timers](#event-blocks--timers)
- [Statements](#statements)
- [Expressions](#expressions)
- [Built-in functions](#built-in-functions)
- [How each construct is lowered](#how-each-construct-is-lowered)
- [Scope rules](#scope-rules)
- [Cost model](#cost-model)
- [Limits](#limits)

## Mental model

Two things happen at two different times:

- **Compile time:** `const`, `def`, locals (`x = ...`), constant folding (scalar, vector,
  comparisons, pure math builtins), and common subexpression elimination (CSE). None of this
  exists in the built prefab — a local is a *name for a call's return value*, not storage.
- **Run time:** Every call in the emitted list, plus the GameObjects generated under `__ultc/`
  to hold persistent state, branches, loops, and timers.

```ult
speed = plane.velocity.magnitude     # compile-time name for the result of two calls
var speed = 0                        # run-time storage: a generated Transform under __ultc/
```

An event block's call list is a **dataflow graph**: call `7` can read call `3`'s return value
(`$3`), and that is the only way a temporary value moves within a single call list.

## Lexical structure

- **Comments** start with `#` outside double-quoted strings and run to end of line (`#` inside
  strings like `"<color=#4EA1FF>ALT #1</color>"` is preserved verbatim).
- **Indentation** is significant (`event`, `timer`, `if`, `elif`, `when`, `else`, `while`,
  `repeat`). Tabs count as four spaces.
- **Line continuation** is automatic whenever parentheses `(...)` remain open.
- **Identifiers:** `[A-Za-z_][A-Za-z_0-9]*`.
- **Numbers:** decimal floats (`1`, `1.5`, `.5`, `1e-3`). There is no separate integer type.
- **Strings:** double-quoted with `\"`, `\\`, and `\n` escapes.
- **Keywords:** `use const var vec flag def static event timer param0 param1 param2 param3 if
  elif when else while repeat call as true false`.

## Types

| Type | Written as | Notes |
|---|---|---|
| `float` | `1.5`, `-2`, `1e3` | only numeric type; boxed invisibly into `Vector3.y` across arithmetic |
| `vec3` | `(1, 0, 0)` or `vec3(x, y, z)` | supports both compile-time literals and runtime expressions |
| `vec2` | `(0, 1)` or `vec2(x, y)` | supports both compile-time literals and runtime expressions |
| `quat` | — | produced by `euler()`, `angleaxis()`, `.rotation`, etc. |
| `bool` | `true`, `false` | |
| `string` | `"text"` | `+` concatenates strings; `fmt()` formats values |
| `obj` | bare target name or `param0..3` | passed as a `UnityEngine.Object` argument |
| `tf` | `UnityEngine.Transform` target | typed for `SetParent` / `set_parent` validation |
| `enum` | `Acceleration`, `Free`, … | `ForceMode`, `ConfigurableJointMotion`, `Space` |

Built-in enum literals:
- `ForceMode`: `Force`, `Impulse`, `VelocityChange`, `Acceleration`
- `ConfigurableJointMotion`: `Locked`, `Limited`, `Free`
- `Space`: `Self`, `World`

## Declarations

All declarations live at column 0 before or between event blocks.

### `use` — name a hierarchy target

```ult
use plane ""            UnityEngine.Rigidbody
use tf    ""            UnityEngine.Transform
use hud   "HUD/Panel"
```

Paths are relative to the prefab root (`""` = root). With a component type, calls bind to that
component; without one, calls bind to the `GameObject` (`SetActive`, `activeInHierarchy`).

### `const` — compile-time constant

```ult
const STALL_SPEED = 13
const HALF        = 1 / 2
const GRAV_DIR    = -(0, 1, 0) * 9.81
const MAX_TURN    = abs(-45)
```

Folded into literals at compile time; zero runtime cost.

### `var`, `vec`, `flag` — run-time persistent state

```ult
var  speed   = 0              # float  in __ultc/var_speed.localPosition.y
vec  lastPos = (0, 0, 0)      # vec3   in __ultc/vec_lastPos.localPosition
flag armed   = false          # bool   in __ultc/flag_armed.activeSelf
```

These survive between frames and cross between event blocks. Initializers are type-checked at
compile time.

### `def` — inline expression macro

```ult
def kmh(v)         = v * 3.6
def remap(x, a, b) = clamp01((x - a) / (b - a))
```

Expanded at the call site, participating in constant folding and CSE. Expression-only, no
recursion.

### `static` — bind any .NET / Unity static method

```ult
static Regex = "System.Text.RegularExpressions.Regex, System, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089"
...
    ok = Regex.IsMatch(path, "^(?!.*Networked)") as bool
```

## Event blocks & timers

```ult
event <target> <kind>:
    <body>
```

| Kind | Component | Field |
|---|---|---|
| `update` / `fixed` / `late` | `UltEvents.UpdateEvents` | `_UpdateEvent` / `_FixedUpdateEvent` / `_LateUpdateEvent` |
| `awake` / `start` | `UltEvents.LifeCycleEvents` | `_AwakeEvent` / `_StartEvent` |
| `enable` / `disable` / `destroy` | `UltEvents.LifeCycleEvents` | `_EnableEvent` / `_DisableEvent` / `_DestroyEvent` |
| `holder` | `UltEvents.UltEventHolder` | `_Event` |
| `delayed` | `UltEvents.DelayedUltEventHolder` | `_Event` |
| `zoneEnter` / `zoneExit` / `zoneOnce` | `SLZ.Marrow.Zones.ZoneEvents` | `onZoneEnter` / `onZoneExit` / `onZoneEnterOneShot` |

Declaring two top-level event blocks targeting the exact same `(target, component, field)` is a
compile error so one block can never silently overwrite another.

### `timer` — delayed / repeating block

```ult
timer beep 0.75:
    horn.Play()
```

Generates `__ultc/timer_beep` with a `DelayedUltEventHolder` (`_Delay = 0.75`). Trigger with
`call beep`. Ending a timer with `call beep` creates a repeating tick (gate it behind an `if`
flag and guard against duplicate loops on `Poolee` respawns).

## Statements

```ult
x = expr                     # compile-time local, or write to var/vec/flag
x += expr                    # var/vec only — lowered to a single Transform.Translate call
x -= expr
target.property = expr       # emits set_<property>
target.Method(a, b)          # emits instance call
target.Method(a) as vec3     # records explicit return type
call holderTarget            # emits holderTarget.Invoke()
```

### `if`, `elif`, `else` and `when`

- **`if` / `elif` / `else`** are **level-triggered**: the matching branch runs on **every**
  evaluation.
- **`when` / `else`** are **edge-triggered**: the `when` arm fires only when the condition
  transitions `false → true`, and `else` fires only on `true → false`. Ideal for one-shot
  state transitions (audio triggers, door latches, mode switches).

```ult
if dist < 10:
    tier = 1
elif dist < 25:
    tier = 2
else:
    tier = 3

when speed >= 13:
    horn.Play()
```

### `while` and `repeat`

```ult
while n >= 1:
    n -= 1

repeat i 3:
    plane.AddForceAtPosition(up, thruster.position + up * i, Acceleration)
```

Each iteration is a real nested `Invoke()` call on the stack — keep loop counts small and
provably terminating.

## Expressions

Operator precedence (loosest to tightest):
1. `||`
2. `&&`
3. `== != < > <= >=`
4. `+ -`
5. `* / %` (`%` lowers to positive `Mathf.Repeat`)
6. unary `-` `!`
7. `.member`, `f(...)`, `as <type>`

Dynamic vectors can be written either with `vec3(x, y, z)` / `vec2(x, y)` or tuple syntax
`(x, y, z)` / `(x, y)`. When all components are constant, they fold to a zero-cost vector
literal; when runtime floats are mixed in, zero constants are omitted and boxed-Y floats are
reused directly without an extra `Dot` unbox.

Unknown properties on custom components can be annotated inline:

```ult
val = myComp.customProp as float
```

## Built-in functions

- **Scalar:** `abs sign sqrt floor ceil round sin cos tan asin acos atan atan2 pow exp log min
  max clamp clamp01 lerp lerpu unlerp smoothstep moveto pingpong repeat approx`
- **Angles (degrees, wrap-aware):** `deltaangle lerpangle movetoangle` (`movetoangle` is
  automatically lowered to `deltaangle + clamp` because `Mathf.MoveTowardsAngle` is stripped in
  some IL2CPP builds!)
- **Vector3:** `vec3 dot cross scale dist mag sqrmag normalize vlerp vlerpu vslerp vmoveto
  clampmag project onplane reflect angle signedangle vmin vmax`
- **Vector2:** `vec2 dot2 mag2 dist2 normalize2` (`dot`, `mag`, `dist`, `normalize` auto-select
  Vector2 overloads when given a `vec2`)
- **Quaternion:** `euler inverse qslerp qlerp lookrot angleaxis fromto qangle qrotateto`
- **Engine:** `gravity() dt() fdt() now() rand(a, b)`
- **Misc:** `name_of(obj) destroy(obj) instantiate(obj) concat(a, b) fmt("{0:F1}", x)`
- **Constants:** `up down fwd back right left zero one PI DEG2RAD RAD2DEG MAXFLOAT`

## How each construct is lowered

- **Float arithmetic:** Boxed in a `Vector3`'s Y component using `Vector3.op_Addition`,
  `op_Subtraction`, `op_Multiply`, `op_Division`; unboxed with `Vector3.Dot(v, (0,1,0))` only
  when a real `float` is required.
- **Comparisons:** `a >= b` lowers to `Mathf.Approximately(a, Mathf.Clamp(b, a, FLOAT_MAX))`.
- **Negation:** `!x` lowers to `Object.Equals(x, Boolean.Parse("False"))`.
- **Variables:** `__ultc/var_<name>` Transform (`localPosition.y`); `+=` uses
  `Transform.Translate` with zero read.
- **Flags:** `__ultc/flag_<name>` GameObject (`activeInHierarchy` / `SetActive`).
- **Branches:** `__ultc/if_N` / `when_N` with `LifeCycleEvents` (`_EnableEvent` / `_DisableEvent`).
  `if` forces `SetActive(false)` before `SetActive(cond)` so true conditions always transition.
- **Boolean `&&` / `||`:** Converts each runtime bool to `0`/`1` via a generated
  `LifeCycleEvents` helper object and sums them.

## Scope rules

- **Runtime locals do not cross block boundaries** (`if`/`elif`/`when`/`while` bodies get their
  own call list, so `$N` indices cannot cross). Store cross-block values in a `var`/`vec`/`flag`.
- **Constant locals, `const`, `def`, `use`, `static`** are visible everywhere.
- `repeat` counters exist only inside their loop body.

## Cost model

| Construct | Runtime cost (approx. calls) |
|---|---|
| `const`, `def`, constant folding, CSE hit | 0 |
| read/write `var`, `vec`, `flag`, or `+=` | 1 |
| float `+ - * /` | 1 (plus 1 to unbox when a `float` is needed) |
| comparison `>= <= ==` | 2 (`< > !=` add `!`) |
| `when` | 1 call + 1 generated object |
| `if` | 2 calls + 1 generated object (+3 calls & 1 object with `else`) |
| `&&` / `\|\|` (runtime) | ~6 calls + 2 objects + 4 blocks — **prefer nested `if` in hot loops** |

Use `python ultc.py file.ult --stats` to inspect per-block call counts and hotspots.

## Limits

- Both arms of every `if`/`elif`/`else` exist in the prefab (no compile-time dead-branch pruning).
- Only properties (`get_`/`set_`) and methods are reachable from UltEvents — never C# fields.
- `__ultc/` is deleted and recreated on every `Apply`; never point hand-authored references inside it.
- Loop iterations share the real call stack (`Invoke()` recursion); keep loop bounds small.
