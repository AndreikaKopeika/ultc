# JavaScript

A JavaScript file is translated into the ultc language and from there into UltEvents. The game has no JavaScript engine, so not everything is available, but you write it as usual.

```=

The file has to end with `.js`. The rest is as in the [quick start](start).

## What is written how

| ultc | JavaScript |
|---|---|
| `use lamp "Lamp" Light` | `const lamp = use("Lamp", Light);` |
| `expose FORCE = 2` | `const FORCE = expose(2);` |
| `var heat = 0` | `let heat = 0;` at the top of the file |
| `event body fixed:` | `on(body, "fixed", () => { … });` |
| `param0` | The parameter of that function |
| `when x > 5:` | `when(x > 5, () => { … });` |
| `else:` after `when` | A second function: `when(x > 5, () => { … }, () => { … });` |
| `after 2:` | `after(2, () => { … });` |
| `repeat i 3:` | `for (let i = 0; i < 3; i++)` |
| `(0, 1, 0)` | `new Vector3(0, 1, 0)` |
| `dt`, `fdt`, `now` | `Time.deltaTime`, `Time.fixedDeltaTime`, `Time.time` |

The names of events are the same, [here they all are](events). Vectors are added and multiplied with the usual signs: `a + b * 2`.

## Types

JavaScript does not write them, and ultc usually finds out by itself. If there is no value yet, or a number has to be whole, a comment helps:

```=

## A longer example

```=

## What else works

`while`, `do`, `switch`, the choice `c ? a : b`, `Math.*`, `toFixed`, `typeOf(Rigidbody)`, `cast(Rigidbody, x)`. The class `Object` of Unity is called `UnityObject`, to tell it from the ordinary one.

## What is missing

Arrays and objects in brackets, classes, `try`, `async`, `import`. ultc points to the line it did not understand.

## Completion in the editor

```=

This writes `ult.d.ts` and `jsconfig.json` into the folder. From then on the editor completes names of classes and methods.

JavaScript itself does not add vectors, so the editor takes `a.position - b.position` for a number. This does not matter for compiling. To get completion back, put `/** @type {Vector3} */` before the name.
