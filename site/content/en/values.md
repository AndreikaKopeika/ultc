# Variables and types

There are two kinds of names. Some live while an event runs. Others remember their value.

```=

`bonus` appears inside the event and is gone with it. `total` is declared with `var` at the beginning of a line, so it keeps the sum until the next press.

Use `var` only for what has to be remembered. An ordinary name costs nothing, while reading or writing a `var` is one call.

## How to declare

| Written | What you get |
|---|---|
| `var speed` | A float, 0 |
| `var ammo: int = 5` | A whole number |
| `var open = false` | True or false |
| `var title = "ready"` | A text |
| `var home = (0, 1, 0)` | A vector |
| `var angle = euler(0, 90, 0)` | A rotation |
| `var last: GameObject` | An object, empty for now |

> `var ammo = 5` without a type is a float. For counters write `: int`. Then the screen shows `5`, and comparisons stay exact.

Vectors and flags have short words: `vec home = (0, 1, 0)` and `flag open`.

## Types

| Type | Example |
|---|---|
| `float` | `1.5` |
| `int` | `5` |
| `bool` | `true`, `false` |
| `string` | `"text"` |
| `vec2`, `vec3` | `(1, 2)`, `(1, 2, 3)` |
| `quat` | `euler(0, 90, 0)` |
| `color` | `color(1, 0, 0)` |
| Any class of the game | `Rigidbody`, `MarrowEntity` |

## Numbers that do not change

`const` is a name for a number. It costs nothing, because it is filled in when compiling.

`expose` is the same, but shown in the Unity window. Put there what you will want to tune: a force, a speed, a time.

```=

## Remembering an object

A variable can hold an object. An empty one equals `null`, and that has to be checked:

```=

## What cannot be kept

Arrays and composite things like `Collision`. Take what you need from them at once, in the same event:

```=

```=
