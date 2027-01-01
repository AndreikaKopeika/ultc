# Python

A Python script is translated into the ultc language and from there into UltEvents. Python itself does not run in the game, so not everything is available, but the syntax is the usual one and editors understand it.

```=

The file has to end with `.py`. The rest is as in the [quick start](start).

## What is written how

| ultc | Python |
|---|---|
| `use lamp "Lamp" Light` | `lamp = use("Lamp", Light)` |
| `expose FORCE = 2` | `FORCE = expose(2.0)` |
| `var ammo: int = 5` | `ammo: int = 5` |
| `event body fixed:` | `@on(body, "fixed")` above a function |
| `param0` | The parameter of that function |
| `a && !b` | `a and not b` |
| `when x > 5:` | `with when(x > 5):` |
| `else:` after `when` | `with otherwise():` |
| `after 2:` | `with after(2):` |
| `repeat i 3:` | `for i in range(3):` |
| `(0, 1, 0)` | `Vector3(0, 1, 0)` |
| `dt`, `fdt`, `now` | `Time.deltaTime`, `Time.fixedDeltaTime`, `Time.time` |

The names of events are the same, [here they all are](events).

## Variables of the file

What is declared at the top of the file is remembered between events. To change such a variable in a function you need a `global` line, as in ordinary Python. Without it you get a local variable of the same name.

## A longer example

```=

## What else works

`while`, `break`, `continue`, `match`, `a < b < c`, `x in (1, 2)`, `a, b = b, a`, the choice `a if c else b`, arguments by name, `math.*`, `random.random()` and `random.uniform(a, b)`.

Numbers behave as in Python: `-7 % 3` is 2, `7 // 2` is 3.

## What is missing

Lists, dictionaries, classes, `try`, generators and imports of other files. ultc points to the line it did not understand.

## Completion in the editor

```=

This writes the file `ult.pyi` into the folder. From then on the editor knows the classes of the game, completes names and shows parameters.
