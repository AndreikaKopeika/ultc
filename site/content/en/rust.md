# Rust

The script describes a structure with objects and data, and events are its methods. ultc turns the text into UltEvents, no Rust gets into the game.

```=

The file has to end with `.rs`. The rest is as in the [quick start](start).

## What is written how

| ultc | Rust |
|---|---|
| `use lamp "Lamp" Light` | A field `#[object("Lamp")] lamp: Light` |
| `expose FORCE = 2` | A field `#[expose(2.0)] force: f32` |
| `var ammo: int = 5` | A field `#[init(5)] ammo: i32` |
| `var last: GameObject` | A field `#[init(None)] last: Option<GameObject>` |
| `event body fixed:` | `#[on(body, fixed)]` above a method |
| `param0` | The parameter of that method |
| `when x > 5:` | `when(x > 5.0, \|\| { … });` |
| `else:` after `when` | `.otherwise(\|\| { … })` |
| `after 2:` | `after(2.0, \|\| { … });` |
| `repeat i 3:` | `for i in 0..3` |
| `dt`, `fdt`, `now` | `Time::deltaTime()`, `Time::fixedDeltaTime()`, `Time::time()` |

## Two rules

- If a method of the game has several versions, its arguments go into one bracket: `AddForce((force, mode))`. Rust has no overloads, hence this form.
- Static properties are called like functions: `Time::deltaTime()`, `Vector3::up()`.

## A longer example

```=

## What else works

`while`, `loop`, `match`, `if` and blocks as values, `(0..10).rev()`, `.step_by(2)`, `const`, `format!`.

## What is missing

`if let`, traits, generics, `Vec`, modules. ultc points to the line it did not understand.

## Completion in the editor

```=

This creates `Cargo.toml` and the folder `ult-types`. rust-analyzer works with them, and `cargo check --examples` checks the scripts with the real Rust compiler.
